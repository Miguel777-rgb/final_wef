@echo off
rem Materializa con HermiT los hechos inferidos y los guarda en rdf\inferencias_hermit.ttl.
rem Requiere Protege 5.6.x (por sus bibliotecas OWL API y HermiT) y un JDK con javac en el PATH.
setlocal
if "%PROTEGE%"=="" set "PROTEGE=D:\protege\Protege-5.6.9-win\Protege-5.6.9"
set "AQUI=%~dp0"
if not exist "%AQUI%lib" powershell -NoProfile -ExecutionPolicy Bypass -File "%AQUI%extraer_libs.ps1" -Protege "%PROTEGE%" -Destino "%AQUI%lib"
set "B=%PROTEGE%\bundles"
set "CP=%B%\owlapi-osgidistribution.jar;%PROTEGE%\plugins\org.semanticweb.hermit-1.4.3.456.jar;%B%\guava.jar;%B%\slf4j-api.jar;%B%\logback-classic.jar;%B%\logback-core.jar;%B%\commons-io.jar;%B%\jsr305.jar;%B%\org.apache.servicemix.bundles.javax-inject.jar;%AQUI%lib\*;%AQUI%build"
if not exist "%AQUI%build\Materializar.class" javac --release 11 -nowarn -encoding UTF-8 -d "%AQUI%build" -cp "%CP%" "%AQUI%Materializar.java" 2>nul
"%PROTEGE%\jre\bin\java.exe" -Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8 "-Dlogback.configurationFile=%AQUI%logback.xml" -cp "%CP%" Materializar "%AQUI%.."
