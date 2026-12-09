param([string]$Protege, [string]$Destino)
# Extrae las bibliotecas internas de OWL API y HermiT que Protege trae empaquetadas.
Add-Type -AssemblyName System.IO.Compression.FileSystem
New-Item -ItemType Directory -Force $Destino | Out-Null
foreach ($jar in @("$Protege\bundles\owlapi-osgidistribution.jar", "$Protege\plugins\org.semanticweb.hermit-1.4.3.456.jar")) {
    $zip = [IO.Compression.ZipFile]::OpenRead($jar)
    foreach ($e in $zip.Entries) {
        if ($e.FullName -like "*.jar") {
            [IO.Compression.ZipFileExtensions]::ExtractToFile($e, (Join-Path $Destino ([IO.Path]::GetFileName($e.FullName))), $true)
        }
    }
    $zip.Dispose()
}
