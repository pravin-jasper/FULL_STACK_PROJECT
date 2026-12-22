import { execFileSync } from 'child_process';
import esbuild from 'esbuild';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
export const ROOT_DIR = path.resolve(__dirname, '..');
export const PUBLIC_DIR = path.resolve(ROOT_DIR, 'public');
export const SRC_DIR = path.resolve(ROOT_DIR, 'src');
export const BUILD_DIR = path.resolve(ROOT_DIR, 'build');

export const jsxInSrcPlugin = {
  name: 'jsx-in-src',
  setup(build) {
    build.onLoad({ filter: /[/\\]src[/\\].*\.css$/ }, () => ({
      contents: '',
      loader: 'js',
    }));
    build.onLoad({ filter: /[/\\]src[/\\].*\.js$/ }, async (args) => {
      const contents = await fs.promises.readFile(args.path, 'utf8');
      return { contents, loader: 'jsx' };
    });
  },
};

export function copyStaticAssets() {
  fs.mkdirSync(BUILD_DIR, { recursive: true });
  fs.mkdirSync(path.join(BUILD_DIR, 'static', 'js'), { recursive: true });
  fs.mkdirSync(path.join(BUILD_DIR, 'static', 'css'), { recursive: true });

  if (fs.existsSync(PUBLIC_DIR)) {
    fs.cpSync(PUBLIC_DIR, BUILD_DIR, { recursive: true, force: true });
  }

  const srcAssets = path.join(SRC_DIR, 'assets');
  if (fs.existsSync(srcAssets)) {
    fs.cpSync(srcAssets, path.join(BUILD_DIR, 'src', 'assets'), {
      recursive: true,
      force: true,
    });
  }
}

export function buildTailwindCss({ minify = true } = {}) {
  const tailwindBin = path.resolve(ROOT_DIR, 'node_modules', '@tailwindcss', 'cli', 'dist', 'index.mjs');
  const args = [
    '-i',
    path.join(SRC_DIR, 'index.css'),
    '-o',
    path.join(BUILD_DIR, 'static', 'css', 'main.css'),
  ];
  if (minify) {
    args.push('--minify');
  }
  execFileSync(process.execPath, [tailwindBin, ...args], { cwd: ROOT_DIR, stdio: 'inherit' });
}

export function getEsbuildOptions({ isDev = false } = {}) {
  return {
    entryPoints: [path.join(SRC_DIR, 'index.js')],
    bundle: true,
    minify: !isDev,
    sourcemap: isDev,
    format: 'iife',
    target: ['es2020'],
    outfile: path.join(BUILD_DIR, 'static', 'js', 'main.js'),
    jsx: 'automatic',
    define: {
      'process.env.NODE_ENV': JSON.stringify(isDev ? 'development' : 'production'),
    },
    plugins: [jsxInSrcPlugin],
    loader: {
      '.png': 'file',
      '.jpg': 'file',
      '.jpeg': 'file',
      '.webp': 'file',
      '.svg': 'file',
      '.gif': 'file',
      '.woff2': 'file',
    },
    logLevel: 'info',
  };
}

export async function runProductionBuild() {
  fs.rmSync(BUILD_DIR, { recursive: true, force: true });
  copyStaticAssets();
  await esbuild.build(getEsbuildOptions({ isDev: false }));
  buildTailwindCss({ minify: true });
  console.log('Built standard React bundle into build/');
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === __filename;
if (isMain) {
  runProductionBuild().catch((err) => {
    console.error(err);
    process.exit(1);
  });
}
