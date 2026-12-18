// Run against a local SonicAudit instance with Node.js and Playwright.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { chromium } = require("playwright");

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "sonicaudit-"));
  try {
    const page = await browser.newPage({ locale: "zh-CN" });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.setDefaultTimeout(6000);
    await page.goto(process.argv[2] || "http://127.0.0.1:8765/");
    const checkWidth = async () => assert.ok(await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth
    ));
    for (const width of [1100, 375]) {
      await page.setViewportSize({ width, height: 800 });
      await checkWidth();
      await page.click("#lang-toggle");
      await checkWidth();
    }

    async function scan(name) {
      const dir = path.join(root, name);
      fs.mkdirSync(dir);
      const file = path.join(dir, "disc.cue");
      fs.writeFileSync(file, 'TITLE "Crème Brûlée"\nFILE "c.wav" WAVE\n', "latin1");
      await page.fill("#dir-input", dir);
      await page.click("#btn-start-scan");
      await page.waitForSelector("#btn-fix-preview");
      assert.ok((await page.textContent("#result-note")).includes(name));
      return file;
    }

    const first = await scan("first");
    const pending = new Promise(resolve => page.route("**/fixes", resolve, { times: 1 }));
    await page.click("#btn-fix-preview");
    const route = await pending;
    const second = await scan("second");
    const response = page.waitForResponse("**/fixes");
    await route.continue();
    await (await response).finished();
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(resolve)));
    assert.ok(await page.isHidden("#fix-drawer"));
    await page.click("#btn-fix-preview");
    await page.waitForSelector("#fix-drawer");
    assert.ok((await page.textContent("#fix-list")).includes(second));
    await checkWidth();
    await page.click("#btn-apply-fixes");
    await page.waitForSelector("#fix-list .badge.ok");
    assert.ok(fs.readFileSync(second, "utf8").includes("Crème Brûlée"));
    assert.ok(fs.readFileSync(first, "latin1").includes("Crème Brûlée"));

    // Four seconds of silent 96 kHz, 24-bit mono PCM.
    const wav = Buffer.alloc(44 + 96000 * 3 * 4);
    wav.write("RIFF");
    wav.writeUInt32LE(wav.length - 8, 4);
    wav.write("WAVEfmt ", 8);
    wav.writeUInt32LE(16, 16);
    wav.writeUInt16LE(1, 20);
    wav.writeUInt16LE(1, 22);
    wav.writeUInt32LE(96000, 24);
    wav.writeUInt32LE(288000, 28);
    wav.writeUInt16LE(3, 32);
    wav.writeUInt16LE(24, 34);
    wav.write("data", 36);
    wav.writeUInt32LE(wav.length - 44, 40);
    const track = path.join(root, "silent.wav");
    fs.writeFileSync(track, wav);
    await page.click('[data-tab="inspect"]');
    await page.fill("#file-input", track);
    await page.click("#btn-inspect-file");
    await page.waitForSelector("#insp-verdicts .badge");
    assert.equal(await page.getByText("数据不足", { exact: true }).count(), 3);
    await checkWidth();
    await page.click("#lang-toggle");
    assert.equal(await page.getByText("Insufficient data", { exact: true }).count(), 3);
    await checkWidth();
    assert.deepEqual(errors, []);
    console.log("Passed: layout, language switch, delayed preview, apply, silent audio");
  } finally {
    await browser.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
