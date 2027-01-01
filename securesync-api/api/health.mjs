export default function health(_request, response) {
  response.setHeader('Cache-Control', 'no-store');
  response.setHeader('Content-Type', 'application/json');
  const ready = Boolean(process.env.BLOB_READ_WRITE_TOKEN);
  response.statusCode = ready ? 200 : 503;
  response.end(JSON.stringify({ service: 'SecureSync', version: 1, ready }));
}
