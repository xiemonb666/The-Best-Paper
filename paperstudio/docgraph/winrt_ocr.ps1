# Offline bridge for Windows PowerShell 5.1. Only image bytes travel over stdin.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.DataWriter, Windows.Storage.Streams, ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and
    $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1
} | Select-Object -First 1

function Wait-WinRTResult($operation, [Type]$type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $task.GetAwaiter().GetResult()
}

$language = [Windows.Globalization.Language]::new([Console]::ReadLine())
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
if (!$engine) { throw "OCR language unavailable: $($language.LanguageTag)" }
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
while ($encoded = [Console]::ReadLine()) {
    $stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
    $writer = [Windows.Storage.Streams.DataWriter]::new($stream)
    $writer.WriteBytes([Convert]::FromBase64String($encoded))
    $null = Wait-WinRTResult $writer.StoreAsync() ([uint32])
    $null = $writer.DetachStream()
    $writer.Dispose()
    $stream.Seek(0)
    $decoder = Wait-WinRTResult ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Wait-WinRTResult $decoder.GetSoftwareBitmapAsync() ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result = Wait-WinRTResult $engine.RecognizeAsync($bitmap) ([Windows.Media.Ocr.OcrResult])
    $lines = foreach ($line in $result.Lines) {
        $words = foreach ($word in $line.Words) {
            $box = $word.BoundingRect
            @{text=$word.Text; bbox=@($box.X, $box.Y, ($box.X + $box.Width), ($box.Y + $box.Height))}
        }
        @{words=@($words)}
    }
    [Console]::WriteLine((ConvertTo-Json -Depth 7 -Compress -InputObject @{lines=@($lines); angle=$result.TextAngle}))
    $bitmap.Dispose()
    $stream.Dispose()
}
