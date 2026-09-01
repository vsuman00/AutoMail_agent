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
        
        # -> Click the 'Campaigns' link in the sidebar to open the campaigns list page.
        # ⚑ Campaigns link
        elem = page.get_by_role('link', name='⚑ Campaigns', exact=True)
        await elem.click(timeout=10000)
        
        # -> Fill the 'Campaign Name' field with 'Test Campaign 1' and click the 'Create Campaign' button.
        # e.g. Q3 Principal Engineer Outreach text field
        elem = page.locator('[id="name"]')
        await elem.wait_for(state="visible", timeout=10000)
        await elem.fill("Test Campaign 1")
        
        # -> Fill the 'Campaign Name' field with 'Test Campaign 1' and click the 'Create Campaign' button.
        # Create Campaign button
        elem = page.get_by_role('button', name='Create Campaign', exact=True)
        await elem.click(timeout=10000)
        
        # -> Click the 'Contacts & Import' link in the left sidebar to add contacts so a campaign can be created.
        # ⇪ Contacts & Import link
        elem = page.get_by_role('link', name='⇪ Contacts & Import', exact=True)
        await elem.click(timeout=10000)
        
        # -> Fill the Manual Entry fields (Email Address, Full Name, Company, Role/Title, Country) and click the 'Add Single Contact' button to add a contact.
        # recruiter@company.com email field
        elem = page.locator('[id="manual-email"]')
        await elem.wait_for(state="visible", timeout=10000)
        await elem.fill("recruiter@example.com")
        
        # -> Fill the Manual Entry fields (Email Address, Full Name, Company, Role/Title, Country) and click the 'Add Single Contact' button to add a contact.
        # e.g. Jane Doe text field
        elem = page.locator('[id="manual-name"]')
        await elem.wait_for(state="visible", timeout=10000)
        await elem.fill("Jane Doe")
        
        # -> Fill the Manual Entry fields (Email Address, Full Name, Company, Role/Title, Country) and click the 'Add Single Contact' button to add a contact.
        # e.g. Acme Corp text field
        elem = page.locator('[id="manual-company"]')
        await elem.wait_for(state="visible", timeout=10000)
        await elem.fill("Acme Corp")
        
        # -> Fill the Manual Entry fields (Email Address, Full Name, Company, Role/Title, Country) and click the 'Add Single Contact' button to add a contact.
        # e.g. Tech Lead Recruiter text field
        elem = page.locator('[id="manual-title"]')
        await elem.wait_for(state="visible", timeout=10000)
        await elem.fill("Tech Lead Recruiter")
        
        # -> Fill the Manual Entry fields (Email Address, Full Name, Company, Role/Title, Country) and click the 'Add Single Contact' button to add a contact.
        # e.g. US or EU text field
        elem = page.locator('[id="manual-region"]')
        await elem.wait_for(state="visible", timeout=10000)
        await elem.fill("US")
        
        # -> Click the 'Add Single Contact' button to submit the manual contact entry.
        # Add Single Contact button
        elem = page.get_by_role('button', name='Add Single Contact', exact=True)
        await elem.click(timeout=10000)
        
        # -> Find the text 'recruiter@example.com' on the Contacts & Import page, then click the 'Campaigns' link in the left sidebar to return to the Campaigns list.
        # ⚑ Campaigns link
        elem = page.get_by_role('link', name='⚑ Campaigns', exact=True)
        await elem.click(timeout=10000)
        
        # -> Select the contact 'Jane Doe <recruiter@example.com>', enter 'Test Campaign 1' into the Campaign Name field, and click the 'Create Campaign' button.
        # contact_ids checkbox
        elem = page.get_by_label('Jane Doe <recruiter@example.com>', exact=True)
        await elem.click(timeout=10000)
        
        # -> Select the contact 'Jane Doe <recruiter@example.com>', enter 'Test Campaign 1' into the Campaign Name field, and click the 'Create Campaign' button.
        # e.g. Q3 Principal Engineer Outreach text field
        elem = page.locator('[id="name"]')
        await elem.wait_for(state="visible", timeout=10000)
        await elem.fill("Test Campaign 1")
        
        # -> Select the contact 'Jane Doe <recruiter@example.com>', enter 'Test Campaign 1' into the Campaign Name field, and click the 'Create Campaign' button.
        # Create Campaign button
        elem = page.get_by_role('button', name='Create Campaign', exact=True)
        await elem.click(timeout=10000)
        
        # -> Select the member 'Jane Doe <recruiter@example.com>' and click the 'Seal exact selection' button to create a sealed batch.
        # contact_ids checkbox
        elem = page.get_by_label('Jane Doe <recruiter@example.com>', exact=True)
        await elem.click(timeout=10000)
        
        # -> Select the member 'Jane Doe <recruiter@example.com>' and click the 'Seal exact selection' button to create a sealed batch.
        # Seal exact selection button
        elem = page.get_by_role('button', name='Seal exact selection', exact=True)
        await elem.click(timeout=10000)
        
        # -> Click the 'Prepare selected batch' button on the campaign detail page to start preparation and create an operation.
        # Prepare selected batch button
        elem = page.get_by_role('button', name='Prepare selected batch', exact=True)
        await elem.click(timeout=10000)
        
        # -> Click the 'Approve' button in the Lifecycle actions area to move the campaign out of DRAFT so preparation can be started.
        # Approve button
        elem = page.get_by_role('button', name='Approve', exact=True)
        await elem.click(timeout=10000)
        
        # -> Click the 'Approve' button in the Lifecycle actions area to move the campaign out of DRAFT so preparation can be started.
        # Prepare selected batch button
        elem = page.get_by_role('button', name='Prepare selected batch', exact=True)
        await elem.click(timeout=10000)
        
        # -> Click the 'Validate eligibility' button to validate campaign eligibility, then Approve and Prepare the selected batch to create a preparation operation.
        # Validate eligibility button
        elem = page.get_by_role('button', name='Validate eligibility', exact=True)
        await elem.click(timeout=10000)
        
        # -> Click the 'Validate eligibility' button to validate campaign eligibility, then Approve and Prepare the selected batch to create a preparation operation.
        # Approve button
        elem = page.get_by_role('button', name='Approve', exact=True)
        await elem.click(timeout=10000)
        
        # -> Click the 'Approve' button in the Lifecycle actions area to approve the campaign.
        # Approve button
        elem = page.get_by_role('button', name='Approve', exact=True)
        await elem.click(timeout=10000)
        
        # -> Click the 'Prepare selected batch' button to start preparation and create an operation (after ensuring the member and sealed batch are selected).
        # contact_ids checkbox
        elem = page.get_by_label('Jane Doe <recruiter@example.com>', exact=True)
        await elem.click(timeout=10000)
        
        # -> Click the 'Prepare selected batch' button to start preparation and create an operation (after ensuring the member and sealed batch are selected).
        # Batch 1 · 1 selected · none dropdown
        elem = page.locator('[id="batch_id"]')
        await elem.click(timeout=10000)
        
        # -> Click the 'Prepare selected batch' button to start preparation and create an operation (after ensuring the member and sealed batch are selected).
        # Prepare selected batch button
        elem = page.get_by_role('button', name='Prepare selected batch', exact=True)
        await elem.click(timeout=10000)
        
        # --> Assertions to verify final state
        
        # --> A preparation operation was created for the campaign and the UI shows it as queued.
        # Assert-outcome: passed
        # Assert: The page URL contains an operation identifier indicating an operation was created.
        await expect(page).to_have_url(re.compile("operation:"), timeout=15000), "The page URL contains an operation identifier indicating an operation was created."
        # Assert-outcome: passed
        # Assert: The operations area shows the operation in a 'queued' state.
        await expect(page.locator("xpath=/html/body/div[2]/div/main/section[2]/div[2]/div/div[1]/div/span[2]").nth(0)).to_have_text("queued", timeout=15000), "The operations area shows the operation in a 'queued' state."
        await asyncio.sleep(5)

    finally:
        if context:
            await context.close()
        if browser:
            await browser.close()
        if pw:
            await pw.stop()

asyncio.run(run_test())
    