import { chromium } from 'playwright';

(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage();
  // Go to plan page
  await page.goto('http://192.168.1.70:9090/plan');
  // Wait for the word "Achat" somewhere (maybe in a navbar)
  await page.waitForSelector('text=/Achat/i', { timeout: 15000 });
  // Try to click the element that contains "Achat"
  try {
    await page.click('text=/Achat/i');
  } catch (e) {
    console.log('Click failed, taking screenshot as-is');
  }
  await page.screenshot({ path: '/home/node/pi-cwd/starter/screenshots/plan-achat-new.png', fullPage: true });
  await browser.close();
})();
