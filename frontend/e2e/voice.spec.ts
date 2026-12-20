import { test, expect } from "@playwright/test";

test.use({
  launchOptions: {
    args: [
      "--use-fake-device-for-media-stream",
      "--use-fake-ui-for-media-stream",
    ],
  },
  permissions: ["microphone"],
});
test("browser microphone, waveform and local verification refusal", async ({
  page,
}) => {
  await page.route("**/me/voice-profile", (route) =>
    route.fulfill({
      json: {
        enrolled: true,
        created_at: new Date().toISOString(),
        cloud: false,
        max_seconds: 20,
        configuration_error: null,
      },
    }),
  );
  await page.route("**/me/voice-test", (route) => {
    expect(route.request().headers()["content-type"]).toContain(
      "multipart/form-data",
    );
    expect(route.request().postDataBuffer()?.length).toBeGreaterThan(500);
    return route.fulfill({ json: { state: "REJECTED" } });
  });
  await page.goto("/");
  await page.getByLabel("Employee username").fill("manager");
  await page.getByLabel("Password").fill("test-counter-123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Voice profile" }).click();
  await page.getByText("Test locally").click();
  await page.getByText("Record phrase").click();
  await expect(page.getByText("Stop recording")).toBeVisible();
  await expect(page.locator(".wave canvas").first()).toBeVisible();
  await page.waitForTimeout(1300);
  await page.getByText("Stop recording").click();
  await page.getByText("Verify locally").click();
  await expect(page.getByText("REJECTED")).toBeVisible();
  await page.getByText("Back to check-in").click();
  await page.getByText("Start shift").click();
  await page.getByRole("link", { name: "Voice" }).click();
  await page.getByText("Transcribe", { exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("manual counter");
});

test("simulated speech through real voice endpoints, Cedar and checkout", async ({
  page,
}) => {
  test.setTimeout(90000);
  await page.goto("/");
  await page.getByLabel("Employee username").fill("cashier");
  await page.getByLabel("Password").fill("test-counter-123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Voice profile" }).click();
  async function record(ms = 1700) {
    await page.getByText("Record phrase").click();
    await expect(page.getByText("Stop recording")).toBeVisible();
    await page.waitForTimeout(ms);
    await page.getByText("Stop recording").click();
    await expect(page.getByText("Recorded", { exact: true })).toBeVisible();
  }
  const recordButton = page.getByRole("button", { name: "Record phrase" });
  await expect(recordButton).toBeDisabled();
  await page.getByRole("checkbox", { name: /I consent/ }).check();
  const prompt = page.locator(".voice-prompt blockquote");
  const first = await prompt.innerText();
  await record(800);
  await page.getByRole("button", { name: "Use recording" }).click();
  await expect(page.getByRole("alert")).toContainText(
    /one second|Too little speech/,
  );
  await expect(prompt).toHaveText(first);
  await expect(page.getByLabel("Play your recording")).toBeVisible();
  await page.getByRole("button", { name: "Re-record" }).click();

  const seen = new Set<string>();
  for (const [index, ms] of [3300, 3500, 3700].entries()) {
    await expect(page.getByText(`Sentence ${index + 1} of 3`)).toBeVisible();
    seen.add(await prompt.innerText());
    await record(ms);
    await expect(page.getByLabel("Play your recording")).toBeVisible();
    await page.getByRole("button", { name: "Use recording" }).click();
    if (index < 2)
      await expect(page.getByText(`Sentence ${index + 2} of 3`)).toBeVisible();
  }
  expect(seen.size).toBe(3);
  await page.getByLabel("Confirm password").fill("test-counter-123");
  await page.getByText("Confirm enrollment").click();
  await expect(page.getByText("Profile saved")).toBeVisible();
  await page.getByText("Back to check-in").click();
  await page.getByText("Start shift").click();
  async function speak() {
    await page.getByRole("button", { name: "Voice order" }).click();
    await record();
    await page.getByText("Verify and run command").click();
  }
  await speak();
  await expect(page.getByText("Verified · Authorized")).toBeVisible();
  await expect(page.getByRole("dialog")).toContainText(
    "₹74 · Awaiting payment review",
  );
  await page.getByText("Back to bill").click();
  await expect(page.locator("aside strong")).toHaveText("₹74");
  await page.getByText("Review bill").click();
  await page.getByText("Confirm bill").click();
  await page.getByText("View receipt").click();
  await expect(
    page.frameLocator("iframe").getByText("Total ₹74.00"),
  ).toBeVisible();
  await page
    .getByRole("dialog", { name: "Receipt" })
    .getByRole("button", { name: "Close" })
    .click();
  await page.getByRole("button", { name: "New order" }).click();
  for (const result of [
    "Speaker not recognized",
    "Authorization denied",
    "Provider offline",
  ]) {
    await speak();
    await expect(page.getByRole("dialog")).toContainText(result);
    await page.getByText("Back to bill").click();
    await expect(page.getByText("Your bill is empty")).toBeVisible();
  }
  await page.getByLabel("Add Tea", { exact: true }).click();
  await page.getByText("Review bill").click();
  await page.getByText("Confirm bill").click();
  await expect(page.getByRole("dialog")).toContainText("₹12");
});
