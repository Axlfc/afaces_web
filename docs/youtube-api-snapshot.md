# Snapshot público de YouTube — API oficial

El workflow semanal consulta YouTube Data API v3 en modo solo lectura. Sustituye el extractor
yt-dlp de CI que devolvía el desafío antiabuso de YouTube. El script local anterior se conserva
para usos autorizados, pero no se emplea como fallback del workflow.

## Configuración administrativa

En Settings → Secrets and variables → Actions del repositorio:
- Secret AFACES_YOUTUBE_API_KEY: clave de un proyecto Google con YouTube Data API v3 habilitada,
  restringida a esa API. No guardar en Git ni logs.
- Variable AFACES_YOUTUBE_CHANNEL_ID: identificador UC... confirmado del canal oficial.

No se necesitan cookies, OAuth de propietario ni acceso para subir vídeos. La API permite
consultas públicas por ID con API key. Referencias:
- https://developers.google.com/youtube/v3/docs/channels/list
- https://developers.google.com/youtube/v3/docs/playlistItems/list
- https://developers.google.com/youtube/v3/docs/videos/list

El script resuelve la playlist de uploads del canal, pagina sus IDs y consulta vídeos en grupos
de 50. El coste en cuota depende del número de páginas y lotes. La ejecución tiene límites
de paginación y timeout. No intenta esquivar restricciones.

## Evidencia

El resultado es un snapshot aislado, schema_version 2, con canal, playlist, captura UTC,
procedencia, estado complete/partial, número de IDs, vídeos públicos y omisiones explicadas.
published_at procede de snippet.publishedAt y **no se presenta como fecha de subida**;
upload_date se conserva como null. No se inventan capítulos ni metadatos ausentes.
Un snapshot parcial se conserva como artefacto con workflow fallido; un error de transporte o
credenciales no genera un snapshot certificado. El catálogo curado no se modifica.

La captura no es una transacción atómica del estado de YouTube; cambios durante la paginación
pueden impedir certificar completitud. No sustituir automáticamente data/metadata.json.

## Prueba real de aceptación

Configurar los dos valores y ejecutar manualmente el workflow Capturar snapshot de YouTube.
Comprobar el resultado, artifact, canal, conteos y estado, y contrastar con vídeos reales.
Confirmar que el commit de master y el catálogo no han cambiado por la captura.
Hasta entonces no dar por resuelta la incidencia #32.
