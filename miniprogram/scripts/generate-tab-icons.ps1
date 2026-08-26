Add-Type -AssemblyName System.Drawing

$outputDirectory = [System.IO.Path]::GetFullPath(
    (Join-Path $PSScriptRoot "..\miniprogram\assets\tabbar")
)
[System.IO.Directory]::CreateDirectory($outputDirectory) | Out-Null

function New-Canvas {
    $bitmap = [System.Drawing.Bitmap]::new(81, 81)
    $bitmap.SetResolution(144, 144)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $graphics.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    return @($bitmap, $graphics)
}

function New-Pen([string]$color, [single]$width) {
    $pen = [System.Drawing.Pen]::new([System.Drawing.ColorTranslator]::FromHtml($color), $width)
    $pen.StartCap = [System.Drawing.Drawing2D.LineCap]::Round
    $pen.EndCap = [System.Drawing.Drawing2D.LineCap]::Round
    $pen.LineJoin = [System.Drawing.Drawing2D.LineJoin]::Round
    return $pen
}

function Save-HomeIcon([string]$path, [string]$color, [single]$width) {
    $canvas = New-Canvas
    $bitmap, $graphics = $canvas
    $pen = New-Pen $color $width
    $graphics.DrawLines($pen, [System.Drawing.PointF[]] @(
        [System.Drawing.PointF]::new(16, 39),
        [System.Drawing.PointF]::new(40.5, 18),
        [System.Drawing.PointF]::new(65, 39)
    ))
    $graphics.DrawLine($pen, 22, 36, 22, 64)
    $graphics.DrawLine($pen, 22, 64, 59, 64)
    $graphics.DrawLine($pen, 59, 64, 59, 36)
    $graphics.DrawLine($pen, 34, 64, 34, 49)
    $graphics.DrawLine($pen, 34, 49, 47, 49)
    $graphics.DrawLine($pen, 47, 49, 47, 64)
    $bitmap.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
    $pen.Dispose()
    $graphics.Dispose()
    $bitmap.Dispose()
}

function Save-RecordsIcon([string]$path, [string]$color, [single]$width) {
    $canvas = New-Canvas
    $bitmap, $graphics = $canvas
    $pen = New-Pen $color $width
    $graphics.DrawLine($pen, 18, 18, 18, 63)
    $graphics.DrawLine($pen, 18, 63, 65, 63)
    $graphics.DrawLines($pen, [System.Drawing.PointF[]] @(
        [System.Drawing.PointF]::new(25, 51),
        [System.Drawing.PointF]::new(36, 39),
        [System.Drawing.PointF]::new(46, 46),
        [System.Drawing.PointF]::new(63, 25)
    ))
    $brush = [System.Drawing.SolidBrush]::new([System.Drawing.ColorTranslator]::FromHtml($color))
    foreach ($point in @(@(25, 51), @(36, 39), @(46, 46), @(63, 25))) {
        $graphics.FillEllipse($brush, $point[0] - 3.5, $point[1] - 3.5, 7, 7)
    }
    $bitmap.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
    $brush.Dispose()
    $pen.Dispose()
    $graphics.Dispose()
    $bitmap.Dispose()
}

function Save-ProfileIcon([string]$path, [string]$color, [single]$width) {
    $canvas = New-Canvas
    $bitmap, $graphics = $canvas
    $pen = New-Pen $color $width
    $graphics.DrawEllipse($pen, 29, 16, 23, 23)
    $graphics.DrawArc($pen, 20, 42, 41, 30, 190, 160)
    $graphics.DrawLine($pen, 20, 58, 20, 63)
    $graphics.DrawLine($pen, 20, 63, 61, 63)
    $graphics.DrawLine($pen, 61, 63, 61, 58)
    $bitmap.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
    $pen.Dispose()
    $graphics.Dispose()
    $bitmap.Dispose()
}

$inactive = "#706779"
$active = "#D92F52"

Save-HomeIcon (Join-Path $outputDirectory "home.png") $inactive 5.5
Save-HomeIcon (Join-Path $outputDirectory "home-active.png") $active 6.5
Save-RecordsIcon (Join-Path $outputDirectory "records.png") $inactive 5.5
Save-RecordsIcon (Join-Path $outputDirectory "records-active.png") $active 6.5
Save-ProfileIcon (Join-Path $outputDirectory "profile.png") $inactive 5.5
Save-ProfileIcon (Join-Path $outputDirectory "profile-active.png") $active 6.5
