import { spawn } from 'child_process';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT_DIR = path.resolve(__dirname, '..');
const IS_PROD = process.argv.includes('--prod');

const PYTHON = process.platform === 'win32' ? 'python' : 'python3';

const children = [];

function launch(name, command, args) {
  const child = spawn(command, args, {
    cwd: ROOT_DIR,
    stdio: 'inherit',
  });
  child.on('exit', (code) => {
    console.error(`[${name}] exited with code ${code}`);
    shutdown(code ?? 1);
  });
  children.push(child);
  return child;
}

function shutdown(code = 0) {
  for (const child of children) {
    try {
      child.kill('SIGTERM');
    } catch {}
  }
  setTimeout(() => process.exit(code), 300).unref();
}

process.on('SIGINT', () => shutdown(0));
process.on('SIGTERM', () => shutdown(0));

launch('backend', PYTHON, [path.join('backend_django', 'serve.py')]);
launch('frontend', process.execPath, [
  path.join('scripts', 'start.js'),
  ...(IS_PROD ? ['--prod'] : []),
]);
