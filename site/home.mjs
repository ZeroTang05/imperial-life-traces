// 人物选择页与地图共享纸色、朱红和中文衬线字。
export function renderHome(profiles) {
  return `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>人生经纬 · 帝王足迹</title>
  <meta name="description" content="沿真实史料查看乾隆与万历皇帝的行程和生平足迹。">
  <style>
    :root{color-scheme:light;background:#f5efe4;color:#2a241e;font-family:system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;--ink:#2a241e;--red:#9b3025;--line:#cdbda6;--muted:#66594e;--serif:"Songti SC","Noto Serif CJK SC",SimSun,serif}
    *{box-sizing:border-box}body{margin:0}main{width:min(100% - 48px,980px);margin:0 auto;padding:clamp(50px,9vh,110px) 0 44px}.masthead{border-top:2px solid var(--red);padding:clamp(24px,5vw,49px) 0 32px}.masthead h1{font-family:var(--serif);font-size:clamp(44px,8vw,84px);letter-spacing:.06em;font-weight:700;line-height:1.14;margin:0}.masthead p{font-size:15px;color:var(--muted);margin:18px 0 0}.choices{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}.person{display:flex;min-height:235px;flex-direction:column;align-items:flex-start;padding:clamp(22px,4vw,36px);border:1px solid var(--line);background:#faf6ee;color:inherit;text-decoration:none;transition:border-color .18s,background .18s}.person:hover,.person:focus-visible{border-color:var(--red);background:#fffaf0}.person:focus-visible{outline:2px solid var(--red);outline-offset:4px}.dynasty{color:var(--red);font-weight:700;font-family:var(--serif);font-size:15px}.person h2{font:700 clamp(26px,4.5vw,41px)/1.25 var(--serif);margin:16px 0 9px}.years{margin:0;color:var(--muted);font-size:14px;font-variant-numeric:tabular-nums}.entry{width:100%;margin-top:auto;padding-top:24px;display:flex;justify-content:space-between;align-items:baseline;gap:12px;color:var(--red);font-size:14px;font-weight:700}.status{color:var(--muted);font-size:12px;font-weight:400;text-align:right}.entry span{white-space:nowrap}footer{border-top:1px solid var(--line);margin-top:38px;padding-top:17px;color:var(--muted);font-size:12px}footer a{color:inherit;text-underline-offset:3px}
    @media(max-width:560px){main{width:calc(100% - 36px)}.choices{grid-template-columns:1fr;gap:13px}.person{min-height:175px}.masthead{padding-bottom:25px}.entry{padding-top:17px}}
    @media(prefers-reduced-motion:reduce){.person{transition:none}}
  </style>
</head>
<body>
  <main>
    <header class="masthead"><h1>人生经纬</h1><p>选择一位皇帝，沿史料记载查看他的行程。</p></header>
    <nav class="choices" aria-label="选择皇帝">${profiles.map((person) => `
      <a class="person" href="/${person.id}/"><span class="dynasty">${person.dynasty}朝</span><h2>${person.name}</h2><p class="years">${person.years}</p><div class="entry"><span>${person.journeys ? '查看出巡' : '查看地图'} ↗</span><small class="status">${person.journeys ? `${person.journeys} 次出巡` : `${person.status ? `${person.status} · ` : ''}${person.events} 条足迹`}</small></div></a>`).join('')}
    </nav>
    <footer><a href="https://github.com/ZeroTang05/imperial-life-traces" rel="noreferrer">开源项目</a> · <a href="/slides/">研究汇报幻灯片</a></footer>
  </main>
</body>
</html>`;
}
