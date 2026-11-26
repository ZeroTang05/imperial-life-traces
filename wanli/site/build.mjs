// 从已经发布的地图数据构建静态页面。
import { execFileSync } from 'node:child_process';
import { copyFileSync, mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { renderHome } from './home.mjs';

const key = process.env.AMAP_WEB_JS_KEY?.trim();
if (!key) throw new Error('请配置高德网页 JS Key（AMAP_WEB_JS_KEY）');

const site = fileURLToPath(new URL('.', import.meta.url));
const output = resolve(process.argv[2] || resolve(site, 'dist'));
const source = 'https://qianlong-preview.wanli-life-trace.pages.dev/';
const profiles = [
  { id: 'wanli', dynasty: '明', name: '万历皇帝' },
  { id: 'qianlong', dynasty: '清', name: '乾隆皇帝' },
];

// 保留线上发布的 JSON 文件及相对链接，渲染器可直接读取。
async function copyPublishedData(path) {
  const response = await fetch(new URL(path, source), { signal: AbortSignal.timeout(120_000) });
  if (!response.ok) throw new Error(`读取 ${path} 失败（HTTP ${response.status}）`);
  const body = await response.text();
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new Error(`读取 ${path} 失败（预期为 JSON）`);
  }
  writeFileSync(resolve(output, path), body);
  return body;
}

async function buildProfile(profile) {
  const { id } = profile;
  const directory = resolve(output, id);
  mkdirSync(directory, { recursive: true });
  const [data] = await Promise.all([
    copyPublishedData(`${id}/footprints.json`).then(JSON.parse),
    copyPublishedData(`${id}/routes.json`),
    ...(id === 'qianlong' ? [
      copyPublishedData('qianlong/coverage.json'),
      copyPublishedData('qianlong/unlocated.json'),
    ] : []),
  ]);
  execFileSync(process.execPath, [resolve(site, 'life-trace.mjs'), 'build',
    resolve(directory, 'footprints.json'), resolve(directory, 'index.html')], { stdio: 'inherit' });
  return { ...profile, years: data.person.years, status: data.person.status, events: data.events.length };
}

const [items] = await Promise.all([
  Promise.all(profiles.map(buildProfile)),
  copyPublishedData('wanli.json'),
  copyPublishedData('routes.json'),
]);
writeFileSync(resolve(output, 'index.html'), renderHome(items));

// 安全密钥由代理保管，网页配置只写入地图使用的 JS Key 与代理地址。
const serviceHost = process.env.AMAP_WEB_JS_SERVICE_HOST?.trim() || undefined;
const config = JSON.stringify({ key, serviceHost }).replaceAll('<', '\\u003c');
writeFileSync(resolve(output, 'lifetrace-amap-config.js'), 'window.__LIFETRACE_AMAP_CONFIG__=' + config + ';\n');
writeFileSync(resolve(output, '_headers'), '/lifetrace-amap-config.js\n  Cache-Control: no-store\n');
copyFileSync(resolve(site, '../../LICENSE'), resolve(output, 'LICENSE'));
