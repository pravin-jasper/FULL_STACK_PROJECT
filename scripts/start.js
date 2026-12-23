import esbuild from 'esbuild';
import fs from 'fs';
import http from 'http';
import https from 'https';
import path from 'path';
import {
  BUILD_DIR,
  PUBLIC_DIR,
  ROOT_DIR,
  SRC_DIR,
  buildTailwindCss,
  copyStaticAssets,
  getEsbuildOptions,
  runProductionBuild,
} from './build.js';

const PORT = Number(process.env.PORT || 3000);
const HOST = process.env.HOST || '0.0.0.0';
const DJANGO_API_TARGET = new URL(process.env.DJANGO_API_URL || 'http://127.0.0.1:8001');
const IS_PROD_SERVE = process.argv.includes('--prod');

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.gif': 'image/gif',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
  '.txt': 'text/plain; charset=utf-8',
};

function proxyToDjango(req, res, attempt = 0) {
  const client = DJANGO_API_TARGET.protocol === 'https:' ? https : http;
  const headers = { ...req.headers, host: DJANGO_API_TARGET.host };

  const proxyReq = client.request(
    {
      protocol: DJANGO_API_TARGET.protocol,
      hostname: DJANGO_API_TARGET.hostname,
      port: DJANGO_API_TARGET.port || (DJANGO_API_TARGET.protocol === 'https:' ? 443 : 80),
      method: req.method,
      path: req.url,
      headers,
    },
    (proxyRes) => {
      res.writeHead(proxyRes.statusCode || 502, proxyRes.headers);
      proxyRes.pipe(res, { end: true });
    },
  );

  proxyReq.on('error', (err) => {
    if (err.code === 'ECONNREFUSED' && attempt < 4 && req.method === 'GET' && !res.headersSent) {
      setTimeout(() => proxyToDjango(req, res, attempt + 1), 200);
      return;
    }
    if (!res.headersSent) {
      res.writeHead(502, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify({ error: 'Python Django API backend unavailable', detail: err.message }));
    }
  });

  req.pipe(proxyReq, { end: true });
}

function serveSafeFile(filePath, res) {
  const ext = path.extname(filePath).toLowerCase();
  const contentType = MIME_TYPES[ext] || 'application/octet-stream';
  res.writeHead(200, {
    'Content-Type': contentType,
    'Cache-Control': ext === '.html' ? 'no-cache' : 'public, max-age=60',
  });
  fs.createReadStream(filePath).pipe(res);
}

function resolveUnder(baseDir, urlPath) {
  const safeRel = path.normalize(decodeURIComponent(urlPath)).replace(/^[/\\]+/, '');
  const full = path.resolve(baseDir, safeRel);
  if (full !== baseDir && !full.startsWith(baseDir + path.sep)) {
    return null;
  }
  return full;
}

async function start() {
  let esbuildCtx = null;
  let watcher = null;

  if (IS_PROD_SERVE) {
    if (!fs.existsSync(path.join(BUILD_DIR, 'static', 'js', 'main.js'))) {
      await runProductionBuild();
    }
  } else {
    copyStaticAssets();
    esbuildCtx = await esbuild.context(getEsbuildOptions({ isDev: true }));
    await esbuildCtx.rebuild();
    await esbuildCtx.watch();
    buildTailwindCss({ minify: false });

    let cssTimer = null;
    watcher = fs.watch(SRC_DIR, { recursive: true }, (_event, filename) => {
      if (!filename || filename.startsWith('assets')) return;
      clearTimeout(cssTimer);
      cssTimer = setTimeout(() => {
        try {
          buildTailwindCss({ minify: false });
        } catch (err) {
          console.error('Tailwind CSS rebuild warning:', err.message);
        }
      }, 120);
    });
  }

  const server = http.createServer((req, res) => {
    const reqUrl = req.url || '/';
    const pathname = reqUrl.split('?')[0];

    if (pathname === '/api' || pathname.startsWith('/api/') || pathname === '/media' || pathname.startsWith('/media/')) {
      proxyToDjango(req, res);
      return;
    }

    const candidateBuild = resolveUnder(BUILD_DIR, pathname === '/' ? '/index.html' : pathname);
    if (candidateBuild && fs.existsSync(candidateBuild) && fs.statSync(candidateBuild).isFile()) {
      serveSafeFile(candidateBuild, res);
      return;
    }

    if (pathname.startsWith('/src/assets/')) {
      const candidateAsset = resolveUnder(ROOT_DIR, pathname);
      if (candidateAsset && fs.existsSync(candidateAsset) && fs.statSync(candidateAsset).isFile()) {
        serveSafeFile(candidateAsset, res);
        return;
      }
    }

    const candidatePublic = resolveUnder(PUBLIC_DIR, pathname);
    if (candidatePublic && fs.existsSync(candidatePublic) && fs.statSync(candidatePublic).isFile()) {
      serveSafeFile(candidatePublic, res);
      return;
    }

    const indexPath = path.join(BUILD_DIR, 'index.html');
    if (fs.existsSync(indexPath)) {
      serveSafeFile(indexPath, res);
      return;
    }
    res.writeHead(404);
    res.end('Not found');
  });

  const shutdown = async () => {
    if (watcher) watcher.close();
    if (esbuildCtx) await esbuildCtx.dispose();
    server.close(() => process.exit(0));
  };
  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);

  server.listen(PORT, HOST, () => {
    console.log(
      `[HarvestBasket React] Listening on http://${HOST}:${PORT} (proxying /api -> ${DJANGO_API_TARGET.origin})`,
    );
  });
}

start().catch((err) => {
  console.error(err);
  process.exit(1);
});
