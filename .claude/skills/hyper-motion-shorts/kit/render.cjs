const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs');
(async () => {
  const [mode, W, H, a, b, outp] = process.argv.slice(2);
  const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const page = await browser.newPage({ viewport: { width: +W, height: +H } });
  page.on('console', m => console.log('PAGE', m.text())); page.on('pageerror', e => console.log('ERR', e.message));
  await page.goto(`http://127.0.0.1:${process.env.PORT||8765}/${process.env.PAGE}/index.html?w=${W}&h=${H}${process.env.Q||""}`);
  await page.waitForFunction(() => window.READY === true, null, { timeout: 300000 });
  if (mode === 'stills') {
    for (const t of a.split(',').map(Number)) {
      const url = await page.evaluate(t => window.renderAt(t), t);
      fs.writeFileSync(`${outp}/s_${String(t).padStart(5, '0')}.jpg`, Buffer.from(url.split(',')[1], 'base64'));
    }
  } else {
    const FPS = 30, f0 = Math.round(+a * FPS), f1 = Math.round(+b * FPS);
    const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', '' + FPS, '-c:v', 'mjpeg', '-i', '-', '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p', outp], { stdio: ['pipe', 'inherit', 'inherit'] });
    const t0 = Date.now();
    for (let f = f0; f < f1; f++) {
      const url = await page.evaluate(t => window.renderAt(t), f / FPS);
      if (!ff.stdin.write(Buffer.from(url.split(',')[1], 'base64'))) await new Promise(r => ff.stdin.once('drain', r));
      if (f % 60 === 0) console.log(outp, f, ((Date.now() - t0) / 1000).toFixed(0) + 's');
    }
    ff.stdin.end(); await new Promise(r => ff.on('close', r));
  }
  await browser.close();
})();
