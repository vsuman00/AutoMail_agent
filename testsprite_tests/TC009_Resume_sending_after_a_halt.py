import asyncio
import re
from playwright import async_api
from playwright.async_api import expect

async def run_test():
    pw = None
    browser = None
    context = None

    try:
        # Start a Playwright session in asynchronous mode
        pw = await async_api.async_playwright().start()

        # Launch a Chromium browser in headless mode with custom arguments
        browser = await pw.chromium.launch(
            headless=True,
            args=[
                "--window-size=1280,720",
                "--disable-dev-shm-usage",
                "--ipc=host",
                "--single-process"
            ],
        )

        # Create a new browser context (like an incognito window)
        context = await browser.new_context()
        # Wider default timeout to match the agent's DOM-stability budget;
        # auto-waiting Playwright APIs (expect, locator.wait_for) inherit this.
        context.set_default_timeout(15000)

        # Open a new page in the browser context
        page = await context.new_page()

        # Interact with the page elements to simulate user flow
        # -> navigate
        await page.goto("http://localhost:3000")
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception:
            pass
        
        # -> Click the 'Safety Controls' link in the sidebar to open the controls page.
        # ⛨ Safety Controls link
        elem = page.get_by_role('link', name='⛨ Safety Controls', exact=True)
        await elem.click(timeout=10000)
        
        # -> Type 'RESUME' into the confirmation field labeled 'Type RESUME to confirm' and click the 'Resume Operations' button.
        # Type RESUME to confirm text field
        elem = page.get_by_placeholder('Type RESUME to confirm', exact=True)
        await elem.wait_for(state="visible", timeout=10000)
        await elem.fill("RESUME")
        
        # -> Type 'RESUME' into the confirmation field labeled 'Type RESUME to confirm' and click the 'Resume Operations' button.
        # Resume Operations button
        elem = page.get_by_role('button', name='Resume Operations', exact=True)
        await elem.click(timeout=10000)
        
        # --> Assertions to verify final state
        
        # --> Resume operation completed (page URL indicates resume).
        # Assert-outcome: passed
        # Assert: Page URL contains '/controls?ok=resumed', indicating the resume action succeeded.
        await expect(page).to_have_url(re.compile("/controls\\?ok=resumed"), timeout=15000), "Page URL contains '/controls?ok=resumed', indicating the resume action succeeded."
        
        # --> Controls page shows active sending state: Circuit Breakers global scope is Clear.
        # Assert-outcome: passed
        # Assert: Circuit Breakers table 'State' cell for the global row equals 'Clear'.
        await expect(page.locator("xpath=/html/body/div[2]/div/main/div/div[3]/section[1]/div[2]/table/tbody/tr/td[2]").nth(0)).to_have_text("Clear", timeout=15000), "Circuit Breakers table 'State' cell for the global row equals 'Clear'."
        await asyncio.sleep(5)

    finally:
        if context:
            await context.close()
        if browser:
            await browser.close()
        if pw:
            await pw.stop()

asyncio.run(run_test())
    