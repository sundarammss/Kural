import { test, expect, type Page } from "@playwright/test";
async function login(page: Page, name: string) {
  await page.goto("/");
  await page.getByLabel("Employee username").fill(name);
  await page.getByLabel("Password").fill("test-counter-123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Start shift" }).click();
  await expect(
    page.getByRole("button", { name: "Add Tea", exact: true }),
  ).toBeEnabled();
}
test("real manual sale, authorization, stock and receipt", async ({ page }) => {
  await login(page, "cashier");
  await page.getByText("Inventory", { exact: true }).click();
  await expect(page.getByText("20000 ml")).toBeVisible();
  await page.getByText("Counter", { exact: true }).click();
  await page.keyboard.press("/");
  await expect(page.getByLabel("Search products")).toBeFocused();
  await page.keyboard.type("chai");
  await page.getByLabel("Add Tea", { exact: true }).click();
  await page.getByLabel("Search products").fill("");
  for (const name of [
    "Increase Tea",
    "Add Coffee",
    "Add Vadai",
    "Increase Vadai",
    "Increase Vadai",
  ])
    await page.getByLabel(name, { exact: true }).click();
  await expect(page.locator("aside strong")).toHaveText("₹74");
  await page.screenshot({ path: "test-results/counter.png" });
  await page.getByLabel("Discount %").fill("6");
  await page.getByText("Apply").click();
  await expect(page.getByRole("alert")).toContainText("Access denied");
  await page.getByLabel("Discount %").fill("0");
  await page.getByText("Apply").click();
  await page.getByRole("button", { name: "UPI" }).click();
  await page.getByText("Review bill").click();
  await expect(page.getByRole("dialog")).toContainText("₹74");
  await page.getByText("Confirm bill").click();
  await expect(page.getByText("Sale recorded")).toBeVisible();
  await page.getByText("View receipt").click();
  await expect(
    page.frameLocator("iframe").getByText("Total ₹74.00"),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByText("New order").click();
  await page.getByText("Inventory", { exact: true }).click();
  await expect(page.getByText("19740 ml")).toBeVisible();
  await page.getByText("Sales", { exact: true }).click();
  await expect(page.locator(".summary")).toContainText("₹74");
  await page.getByText("End shift", { exact: true }).click();
  await page.getByText("Confirm end shift").click();
  await expect(page.getByText("Start shift")).toBeVisible();
});
test("owner employee creation and audit", async ({ page }) => {
  await login(page, "owner");
  await page.getByText("Employees", { exact: true }).click();
  await page.getByText("Add employee").click();
  await page.getByLabel("Username").fill("shopassistant");
  await page.getByLabel("Password").fill("example-test-123");
  await page.getByText("Confirm employee").click();
  await expect(page.getByText("shopassistant")).toBeVisible();
  await page.getByText("Audit", { exact: true }).click();
  await expect(page.getByText("CreateEmployee").first()).toBeVisible();
  await page.getByLabel("Sign out").click();
  await page.getByText("Confirm sign out").click();
  await expect(page.getByText("Sign in", { exact: true })).toBeVisible();
});
test("phone checkout and drawer keyboard dismissal", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 720 });
  await login(page, "manager");
  await page.getByLabel("Add Tea", { exact: true }).click();
  await expect(page.locator(".mobile-total")).toContainText("₹12");
  await page.screenshot({ path: "test-results/mobile.png" });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375);
  await page.getByText(/View bill/).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByText(/View bill/).click();
  await page.getByText("Review bill").click();
  await page.getByText("Confirm bill").click();
  await expect(page.getByText("Sale recorded")).toBeVisible();
});

test("credit sales, diagnostics and a partial repayment", async ({ page }) => {
  await login(page, "owner");
  for (const item of ["Vadai", "Coffee"]) {
    await page.getByLabel("Add " + item, { exact: true }).click();
    await page.getByRole("button", { name: "Credit", exact: true }).click();
    await page.getByLabel("Credit customer").fill("Kumar");
    await page.getByText("Review bill").click();
    await expect(page.getByRole("dialog")).toContainText("Kumar");
    await page.getByText("Confirm credit sale").click();
    await page.getByRole("button", { name: "New order" }).click();
  }
  await page.getByRole("link", { name: "Credit" }).click();
  await expect(page.locator(".summary")).toContainText("₹30");
  await page.getByText("View ledger").click();
  await page.getByLabel("Amount in rupees").fill("10");
  await page.getByText("Record repayment").click();
  await page.getByText("Confirm entry").click();
  await expect(page.locator(".summary")).toContainText("₹20");
  await page.getByRole("link", { name: "Sales" }).click();
  await expect(page.locator(".metrics")).toContainText("₹30");
  await expect(page.locator(".performance").first()).toContainText("sold");
  await page.getByText("End shift", { exact: true }).click();
  await page.getByText("Confirm end shift").click();
  await expect(page.getByText("Start shift")).toBeVisible();
});
