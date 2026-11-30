// 从仓库中的公开数据快照构建静态页面。
import { execFileSync } from 'node:child_process';
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gunzipSync } from 'node:zlib';
import { renderHome } from './home.mjs';

const key = process.env.AMAP_WEB_JS_KEY?.trim();
if (!key) throw new Error('请配置高德网页 JS Key（AMAP_WEB_JS_KEY）');

const site = fileURLToPath(new URL('.', import.meta.url));
const output = resolve(process.argv[2] || resolve(site, 'dist'));
const maps = resolve(site, '../../data/maps');
const profiles = [
  { id: 'wanli', dynasty: '明', name: '万历皇帝' },
  { id: 'qianlong', dynasty: '清', name: '乾隆皇帝' },
];

// 还原公开 JSON 文件，维持现有的数据路径。
function unpackData(path) {
  const body = gunzipSync(readFileSync(resolve(maps, path + '.gz')));
  writeFileSync(resolve(output, path), body);
  return body;
}

function buildProfile(profile) {
  const { id } = profile;
  const directory = resolve(output, id);
  mkdirSync(directory, { recursive: true });
  const data = JSON.parse(unpackData(`${id}/footprints.json`));
  unpackData(`${id}/routes.json`);
  if (id === 'qianlong') {
    unpackData('qianlong/coverage.json');
    unpackData('qianlong/unlocated.json');
  }
  const renderer = resolve(site, 'life-trace.mjs');
  const fullMap = id === 'qianlong' ? resolve(directory, 'footprints', 'index.html') : resolve(directory, 'index.html');
  execFileSync(process.execPath, [renderer, 'build', resolve(directory, 'footprints.json'), fullMap], { stdio: 'inherit' });
  const item = { ...profile, years: data.person.years, status: data.person.status, events: data.events.length };
  if (id === 'qianlong') {
    const journeys = resolve(directory, 'journeys.json');
    copyFileSync(resolve(site, '../../data/qianlong-journeys.json'), journeys);
    execFileSync(process.execPath, [renderer, 'build', journeys, resolve(directory, 'index.html')], { stdio: 'inherit' });
    item.journeys = JSON.parse(readFileSync(journeys, 'utf8')).trips.length;
  }
  return item;
}

const items = profiles.map(buildProfile);
unpackData('wanli.json');
unpackData('routes.json');
writeFileSync(resolve(output, 'index.html'), renderHome(items));

// 安全密钥由代理保管，网页配置只写入地图使用的 JS Key 与代理地址。
const serviceHost = process.env.AMAP_WEB_JS_SERVICE_HOST?.trim() || undefined;
const config = JSON.stringify({ key, serviceHost }).replaceAll('<', '\\u003c');
writeFileSync(resolve(output, 'lifetrace-amap-config.js'), 'window.__LIFETRACE_AMAP_CONFIG__=' + config + ';\n');
copyFileSync(resolve(site, '../../LICENSE'), resolve(output, 'LICENSE'));
