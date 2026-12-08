// 把两位皇帝的足迹数据构建为共用地图组件的静态站。
import { execFileSync } from 'node:child_process';
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { renderHome } from './home.mjs';

const key = process.env.AMAP_WEB_JS_KEY?.trim();
if (!key) throw new Error('请配置高德网页 JS Key（AMAP_WEB_JS_KEY）');

const site = fileURLToPath(new URL('.', import.meta.url));
const [firstArg, secondArg] = process.argv.slice(2);
const sample = firstArg === '--sample';
const output = resolve((sample ? secondArg : firstArg) || resolve(site, sample ? 'dist-sample' : 'dist'));
const profiles = [
  { id: 'qianlong', dynasty: '清', name: '乾隆皇帝', input: '../qianlong/qianlong.json',
    routes: '../qianlong/跨城行程.json', coverage: '../qianlong/史料覆盖.json' },
  { id: 'wanli', dynasty: '明', name: '万历皇帝', input: '../wanli/wanli.json', routes: '../wanli/跨城行程.json' },
];

const readJson = (path) => JSON.parse(readFileSync(resolve(site, path), 'utf8'));
// 浏览器仅需公开引文和出处链接，校对文件保留在本地。
const publicSource = ({ label, url }) => ({ label, url });

function buildProfile(profile) {
  const { dataset, itinerary } = sample
    ? readJson(`examples/${profile.id}.json`)
    : { dataset: readJson(profile.input), itinerary: readJson(profile.routes) };
  const coverage = sample ? undefined : profile.coverage;
  const directory = resolve(output, profile.id);
  mkdirSync(directory, { recursive: true });
  for (const event of dataset.events.concat(dataset.unmappedEvents || [])) event.sources = event.sources.map(publicSource);
  const eventIds = new Set(dataset.events.map((event) => event.id));
  const routes = itinerary.routes.map(({ id, name, year, from, destination, modernCities, stops }, index) => ({
    id: id || `${profile.id}-${index + 1}`, name, year, from, destination, modernCities,
    stops: stops.map(({ id, date, place, title, kind, location, source }) => ({
      id, date, place, title, kind, location, source: publicSource(source),
    })),
  }));
  const undated = itinerary.retrospective.map(({ date, place, title, location, source }) => ({
    date, place, title, location, source: publicSource(source),
  }));
  const tripOrder = new Map(dataset.events.map((event, index) => [event.id, index]));
  const trips = routes.map((route) => ({ id: route.id, name: route.name, year: route.year,
    eventIds: [...new Set(route.stops.map((stop) => stop.id).filter((id) => eventIds.has(id)))],
  })).filter((trip) => trip.eventIds.length);
  for (const trip of trips) trip.eventIds.sort((left, right) => tripOrder.get(left) - tripOrder.get(right));
  const dataFile = resolve(directory, 'footprints.json');
  writeFileSync(dataFile, JSON.stringify({ ...dataset, profile: profile.id, trips, coverage: Boolean(coverage) }));
  execFileSync(process.execPath, [resolve(site, 'life-trace.mjs'), 'build', dataFile,
    resolve(directory, 'index.html')], { stdio: 'inherit' });
  const routesFile = resolve(directory, 'routes.json');
  // 万历数据的旧地址维持原有字段，供已发布的链接继续访问。
  writeFileSync(routesFile, JSON.stringify({ subject: itinerary.subject, routes, undated }, null, 2));
  if (coverage) copyFileSync(resolve(site, coverage), resolve(directory, 'coverage.json'));
  if (dataset.unmappedEvents?.length) writeFileSync(resolve(directory, 'unlocated.json'), JSON.stringify(dataset.unmappedEvents));
  if (profile.id === 'wanli') {
    writeFileSync(resolve(output, 'wanli.json'), JSON.stringify(dataset));
    writeFileSync(resolve(output, 'routes.json'), JSON.stringify({ subject: itinerary.subject,
      routes: routes.map(({ id, ...route }) => route), undated }, null, 2));
  }
  return { ...profile, years: dataset.person.years, status: dataset.person.status, events: dataset.events.length };
}

const items = profiles.map(buildProfile);
const homeDir = resolve(output, 'home');
mkdirSync(homeDir, { recursive: true });
writeFileSync(resolve(homeDir, 'index.html'), renderHome(items));
copyFileSync(resolve(output, 'qianlong', 'index.html'), resolve(output, 'index.html'));
// 网页可读取代理地址，安全密钥由代理保存。
const serviceHost = process.env.AMAP_WEB_JS_SERVICE_HOST?.trim() || undefined;
const config = JSON.stringify({ key, serviceHost }).replaceAll('<', '\\u003c');
writeFileSync(resolve(output, 'lifetrace-amap-config.js'), 'window.__LIFETRACE_AMAP_CONFIG__=' + config + ';\n');
writeFileSync(resolve(output, '_headers'), '/lifetrace-amap-config.js\n  Cache-Control: no-store\n');
copyFileSync(resolve(site, '../LICENSE'), resolve(output, 'LICENSE'));
