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
test("browser microphone, waveform and cloud verification refusal", async ({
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
    expect(route.request().headers()["x-pyannote-consent"]).toBe("yes");
    expect(route.request().headers()["content-type"]).toContain(
      "multipart/form-data",
    );
    expect(route.request().postDataBuffer()?.length).toBeGreaterThan(500);
    return route.fulfill({
      json: {
        state: "REJECTED",
        detected_seconds: 2.4,
        speech_seconds: 0,
        verification_reason: "below_threshold",
      },
    });
  });
  await page.goto("/");
  await page.getByLabel("Employee username").fill("manager");
  await page.getByLabel("Password").fill("test-counter-123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Voice profile" }).click();
  await page.getByText("Test voice").click();
  await page.getByText("Record phrase").click();
  await expect(page.getByText("Stop recording")).toBeVisible();
  await expect(page.locator(".wave canvas").first()).toBeVisible();
  await page.waitForTimeout(1300);
  await page.getByText("Stop recording").click();
  await page.getByText("Verify with pyannoteAI").click();
  await expect(page.getByText("REJECTED")).toBeVisible();
  await expect(page.getByText("Detected 2.4s of speech")).toBeVisible();
  await expect(page.getByText("Matched 0s of speech")).toHaveCount(0);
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
  await expect(
    page.getByRole("button", { name: "Test voice" }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.getByText("Back to check-in").click();
  await page.getByText("Start shift").click();
  async function speak() {
    await page.getByRole("button", { name: "Voice order" }).click();
    const send = page.getByText("Stop and send order");
    await expect(send).toBeVisible();
    await page.waitForTimeout(1700);
    await send.click();
  }
  await speak();
  await expect(page.getByText("Verified · Authorized")).toBeVisible();
  const review = page.getByRole("dialog", { name: "Verify voice bill" });
  await expect(review).toContainText("Rendu tea, oru coffee, moonu vadai");
  await expect(review).toContainText("₹74");
  await review.getByRole("button", { name: "UPI" }).click();
  await expect(review).toContainText("Record as UPI");
  await expect(page.locator("aside strong")).toHaveText("₹74");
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

test("Speak starts listening and a pause submits a due check without checkout", async ({
  page,
}) => {
  // Only the microphone level and speech endpoints are simulated.
  await page.addInitScript(() => {
    const starts = new WeakMap<AnalyserNode, number>();
    AnalyserNode.prototype.getFloatTimeDomainData = function (data) {
      if (!starts.has(this)) starts.set(this, performance.now());
      data.fill(performance.now() - starts.get(this)! < 1700 ? 0.2 : 0);
    };
  });
  await page.route("**/me/voice-profile", (route) =>
    route.fulfill({
      json: {
        enrolled: true,
        cloud: true,
        tts: true,
        agent: true,
        max_seconds: 20,
        configuration_error: null,
      },
    }),
  );
  await page.route("**/voice/commands/sample/reply", (route) => {
    expect(route.request().headers()["x-speech-consent"]).toBe("yes");
    return route.fulfill({ status: 503, json: { message: "Busy" } });
  });
  let submissions = 0;
  await page.route("**/voice/commands", (route) => {
    submissions++;
    expect(route.request().headers()["x-interpret"]).toBe("yes");
    return route.fulfill({
      status: 202,
      json: { command_id: "sample", state: "VERIFYING", verified: false },
    });
  });
  await page.route("**/voice/commands/sample", (route) =>
    route.fulfill({
      json: {
        command_id: "sample",
        state: "COMPLETED",
        verified: true,
        authorized: true,
        can_speak: true,
        transcript: "How much does Kumar owe?",
        actions: ["get_due"],
        due: { customer: "Kumar", due_paise: 3000 },
      },
    }),
  );
  await page.goto("/");
  await page.getByLabel("Employee username").fill("owner");
  await page.getByLabel("Password").fill("test-counter-123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Start shift" }).click();
  await page.getByLabel(/Read replies aloud/).check();
  await page.getByRole("button", { name: "Voice order" }).click();
  await expect(page.getByText("Stop and send order")).toBeVisible();
  await expect(page.getByRole("dialog")).toContainText("Kumar owes ₹30", {
    timeout: 12000,
  });
  await expect(page.getByText(/Audio unavailable/)).toBeVisible();
  expect(submissions).toBe(1);
  await page.getByText("Back to bill").click();
  await expect(page.getByText("Your bill is empty")).toBeVisible();
});

test("Free mode streams before stop then prepares a real draft without enrollment", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByLabel("Employee username").fill("manager");
  await page.getByLabel("Password").fill("test-counter-123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Start shift" }).click();
  await page.getByRole("switch", { name: /Free mode/ }).check();
  await page.getByRole("button", { name: "Free mode voice order" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.locator("blockquote")).toHaveText("Two");
  await dialog.getByText("Stop and send").click();
  const review = page.getByRole("dialog", { name: "Verify voice bill" });
  await expect(review).toContainText("Speaker unchecked");
  await expect(review).toContainText("₹74");
  await review.getByText("Confirm & speak next").click();
  const free = page.getByRole("dialog", { name: "Free mode" });
  await expect(free).toContainText("Sale recorded");
  await expect(free.locator("blockquote")).toHaveText("Two");
  await free.getByText("Stop and send").click();
  const stock = page.getByRole("dialog", { name: "Add stock" });
  await expect(stock).toContainText("2000 ml");
  await page.route(
    "**/inventory/changes/*/confirm",
    (route) =>
      route.fulfill({ status: 503, json: { message: "Please retry" } }),
    { times: 1 },
  );
  await stock.getByText("Confirm & speak next").click();
  await expect(stock).toContainText("Please retry");
  await expect(page.getByText("Stop and send", { exact: true })).toHaveCount(0);
  await stock.getByText("Confirm & speak next").click();
  await expect(free).toContainText("Milk saved");
  await expect(free.locator("blockquote")).toHaveText("Two");
  await free.getByText("Stop and send").click();
  await expect(free).toContainText("Low inventory");
  await free.getByText("Confirm & speak next").click();
  await expect(free.locator("blockquote")).toHaveText("Two");
  await free.getByText("Stop and send").click();
  await expect(free).toContainText("Kumar owes");
  await free.getByText("Confirm & speak next").click();
  await expect(free.locator("blockquote")).toHaveText("Two");
  await free.getByText("Back to bill").click();
});
