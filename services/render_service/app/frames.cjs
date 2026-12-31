const fs = require("node:fs/promises");
const path = require("node:path");
const { launch } = require("puppeteer-core");

async function render(directory, executable) {
  const browser = await launch({
    executablePath: executable,
    headless: "shell",
    args: ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--disable-software-rasterizer"],
  });
  try {
    const page = await browser.newPage();
    await page.setViewport({width: 960, height: 540});
    const files = await fs.readdir(directory);
    for (const filename of files.filter((name) => name.endsWith(".html"))) {
      const source = await fs.readFile(path.join(directory, filename), "utf8");
      await page.setContent(source, {waitUntil: "domcontentloaded", timeout: 12000});
      await page.screenshot({path: path.join(directory, filename.replace(/\.html$/, ".png"))});
    }
  } finally {
    await browser.close();
  }
}

render(process.argv[2], process.argv[3]).catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
