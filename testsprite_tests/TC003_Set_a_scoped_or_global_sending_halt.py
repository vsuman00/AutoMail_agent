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
        
        # -> Click the 'Safety Controls' link in the left sidebar to open the controls page.
        # ⛨ Safety Controls link
        elem = page.get_by_role('link', name='⛨ Safety Controls', exact=True)
        await elem.click(timeout=10000)
        
        # -> Fill the 'Reason for halt' field with 'Testing halt - QA' and click the 'Activate Halt' button.
        # Reason for halt text field
        elem = page.get_by_placeholder('Reason for halt', exact=True)
        await elem.wait_for(state="visible", timeout=10000)
        await elem.fill("Testing halt - QA")
        
        # -> Fill the 'Reason for halt' field with 'Testing halt - QA' and click the 'Activate Halt' button.
        # Activate Halt button
        elem = page.get_by_role('button', name='Activate Halt', exact=True)
        await elem.click(timeout=10000)
        
        # --> Assertions to verify final state
        
        # --> The controls table shows the global scope is halted.
        # Assert-outcome: passed
        # Assert: Verify the scope row's state cell shows 'Halted'.
        await expect(page.locator("xpath=/html/body/div[2]/div/main/div/div[3]/section[1]/div[2]/table/tbody/tr/td[2]").nth(0)).to_have_text("Halted", timeout=15000), "Verify the scope row's state cell shows 'Halted'."
        
        # --> The halt reason 'Testing halt - QA' is recorded in the table.
        # Assert-outcome: passed
        # Assert: Verify the halt reason is recorded as 'Testing halt - QA'.
        await expect(page.locator("xpath=/html/body/div[2]/div/main/div/div[3]/section[1]/div[2]/table/tbody/tr/td[3]").nth(0)).to_have_text("Testing halt - QA", timeout=15000), "Verify the halt reason is recorded as 'Testing halt - QA'."
        await asyncio.sleep(5)

    finally:
        if context:
            await context.close()
        if browser:
            await browser.close()
        if pw:
            await pw.stop()

asyncio.run(run_test())
    