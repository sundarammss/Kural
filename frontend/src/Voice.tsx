import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import WaveSurfer from "wavesurfer.js";
import RecordPlugin from "wavesurfer.js/dist/plugins/record.esm.js";
import { Mic, Square } from "lucide-react";
import { api, useData, when, money, type Bill } from "./lib/api";
import { Button } from "./components/ui/button";
import { Problem, Modal } from "./shared";
import { CreditReview, type Charge, type Account } from "./Credit";
import { Diagnostics, type Summary, type Performance } from "./Diagnostics";
import { selectSentences } from "./enrollmentSentences";

const profile = "/me/voice-profile";
type Profile = {
  enrolled: boolean;
  created_at: string | null;
  cloud: boolean;
  stt_provider: string;
  tts?: boolean;
  needs_replacement?: boolean;
  agent: boolean;
  configuration_error: string | null;
  max_seconds: number;
};
type Verification = {
  detected_seconds?: number;
  verification_reason?:
    "no_speech" | "below_threshold" | "ambiguous" | "insufficient_match" | null;
  state: string;
  speech_seconds?: number;
};
export type Job = Verification & {
  speaker_path?: string;
  command_id: string;
  verified: boolean;
  can_speak?: boolean;
  message?: string;
  transcript?: string;
  actions?: string[];
  authorized?: boolean;
  draft?: Bill;
  low_stock?: {
    name: string;
    balance: number;
    unit: string;
    minimum: number;
  }[];
  limited_products?: { name: string; balance: number }[];
  stock_change?: {
    id: string;
    create: boolean;
    name: string;
    unit: string;
    opening: number;
    balance: number;
    delta: number;
    minimum: number;
  };
  stock?: { name: string; balance: number; unit: string };
  sales?: Summary;
  credit?: Account;
  due?: Account;
  charge?: Charge;
  performance?: Performance;
  name?: string;
  price_paise?: number;
};
type Mode = "Enroll" | "Test voice" | "Transcribe" | "Delete";

export function Voice({
  employee,
  shift,
}: {
  employee: string;
  shift: boolean;
}) {
  const info = useData<Profile>(profile);
  const [selection, choose] = useState<Mode>();
  const [saved, setSaved] = useState(false);
  const data = info.data;
  if (!data)
    return info.error ? (
      <Problem error={info.error} />
    ) : (
      <p>Loading profile…</p>
    );
  const mode: Mode = data.enrolled ? (selection ?? "Test voice") : "Enroll";
  const modes: Mode[] = ["Enroll"];
  if (data.enrolled) {
    modes.push("Test voice");
    if (shift) modes.push("Transcribe");
  }
  if (data.enrolled || data.needs_replacement) modes.push("Delete");
  return (
    <section className="records stack voice">
      <h1>Voice profile</h1>
      {saved && <strong role="status">Profile saved</strong>}
      <p>
        {data.needs_replacement
          ? "Replace your previous profile to use pyannoteAI. Your old recordings and embedding will not be uploaded."
          : data.created_at
            ? "Enrolled · " + when(data.created_at)
            : "Set up pyannoteAI speaker identification"}
      </p>
      <div className="row" style={{ flexWrap: "wrap" }}>
        {modes.map((m) => (
          <Button
            key={m}
            aria-pressed={mode === m}
            variant={mode === m ? "default" : "outline"}
            onClick={() => {
              setSaved(false);
              choose(m);
            }}
          >
            {m === "Enroll" && (data.enrolled || data.needs_replacement)
              ? "Replace"
              : m}
          </Button>
        ))}
      </div>
      <Recorder
        key={mode}
        mode={mode}
        info={data}
        employee={employee}
        refresh={async () => {
          const updated = await info.refetch();
          setSaved(!!updated.data?.enrolled);
          choose(undefined);
        }}
      />
    </section>
  );
}

export function SpokenReply({ command }: { command: string }) {
  const [src, setSrc] = useState<string>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    let url: string | undefined;
    const timer = setTimeout(() => {
      api<Blob>(
        "/voice/commands/" + command + "/reply",
        "POST",
        undefined,
        undefined,
        { "X-Speech-Consent": "yes" },
      )
        .then((blob) => {
          if (active) {
            url = URL.createObjectURL(blob);
            setSrc(url);
          }
        })
        .catch(() => {
          if (active) setFailed(true);
        });
    }, 0);
    return () => {
      active = false;
      clearTimeout(timer);
      if (url) URL.revokeObjectURL(url);
    };
  }, [command]);
  if (failed)
    return (
      <small role="status">Audio unavailable. Read the result below.</small>
    );
  return src ? (
    <audio
      style={{ maxWidth: "100%" }}
      aria-label="Spoken reply"
      controls
      autoPlay
      src={src}
      onError={() => setFailed(true)}
    />
  ) : (
    <small role="status">Preparing spoken reply…</small>
  );
}

export type OrderContext = {
  next: (message?: string) => void;
  notice: string;
  speak: boolean;
  bill: Bill | null;
  previous?: string;
  accept: (
    draft: Bill,
    command: string,
    transcript?: string,
    customer?: string,
  ) => void;
  lock: (locked: boolean) => void;
};
export function VoiceOrder({
  next,
  notice,
  speak,
  bill,
  previous,
  accept,
  close,
}: {
  bill: Bill | null;
  previous?: string;
  speak: boolean;
  accept: OrderContext["accept"];
  next: OrderContext["next"];
  notice: string;
  close: () => void;
}) {
  const info = useData<Profile>(profile);
  const [locked, lock] = useState(false);
  const data = info.data;
  return (
    <Modal title="Voice order" close={close} locked={locked}>
      {notice && <strong role="status">{notice}</strong>}
      {info.error ? (
        <Problem error={info.error} />
      ) : !data ? (
        <p>Checking voice profile…</p>
      ) : !data.enrolled ? (
        <p>
          Enroll or replace your profile in Voice for pyannoteAI before placing
          orders. Manual billing is available.
        </p>
      ) : !data.agent ? (
        <p role="alert">Agent unavailable. Use the manual counter.</p>
      ) : (
        <Recorder
          mode="Transcribe"
          info={data}
          order={{ speak, bill, previous, accept, lock, next, notice }}
        />
      )}
      <Button disabled={locked} onClick={close}>
        Back to bill
      </Button>
    </Modal>
  );
}

function Playback({ clip }: { clip: Blob }) {
  const player = useRef<HTMLAudioElement>(null);
  useEffect(() => {
    const element = player.current!;
    const url = URL.createObjectURL(clip);
    element.src = url;
    return () => {
      element.removeAttribute("src");
      URL.revokeObjectURL(url);
    };
  }, [clip]);
  return <audio ref={player} controls aria-label="Play your recording" />;
}

// A browser volume gate ends the utterance. Identity is still checked by pyannoteAI.
function monitorPause(stream: MediaStream, finish: () => void) {
  const context = new AudioContext();
  const source = context.createMediaStreamSource(stream);
  const analyser = context.createAnalyser();
  source.connect(analyser);
  const samples = new Float32Array(analyser.fftSize);
  let voiced = 0,
    quiet = 0;
  const timer = window.setInterval(() => {
    analyser.getFloatTimeDomainData(samples);
    const energy = samples.reduce((n, v) => n + v * v, 0) / samples.length;
    if (energy > 0.00015) {
      voiced++;
      quiet = 0;
    } else if (voiced >= 10 && ++quiet >= 14) {
      clearInterval(timer);
      finish();
    }
  }, 100);
  return () => {
    clearInterval(timer);
    source.disconnect();
    void context.close();
  };
}

function Recorder({
  mode,
  info,
  employee,
  refresh,
  order,
}: {
  mode: Mode;
  info: Profile;
  employee?: string;
  refresh?: () => Promise<void>;
  order?: OrderContext;
}) {
  const enroll = mode === "Enroll",
    remove = mode === "Delete",
    cloud = mode === "Transcribe";
  const required = remove ? 0 : enroll ? 3 : 1;
  const wave = useRef<HTMLDivElement>(null);
  const recorder = useRef<RecordPlugin | null>(null);
  const sendOnStop = useRef<((clip: Blob) => void) | null>(null);
  const password = useRef<HTMLInputElement>(null);
  const [clips, setClips] = useState<Blob[]>([]);
  const [sentences, setSentences] = useState(() =>
    enroll ? selectSentences() : [],
  );
  const [consent, setConsent] = useState(false);
  const [candidate, setCandidate] = useState<Blob | null>(null);
  const [speechSeconds, setSpeechSeconds] = useState(0);
  const [status, setStatus] = useState("Ready");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [text, setText] = useState("");
  const [result, show] = useState<(Verification & Partial<Job>) | null>(null);
  const mounted = useRef(false);
  const begin = useRef<HTMLButtonElement>(null);
  const monitor = useRef<(() => void) | null>(null);
  const live = !!order;
  const [guided, setGuided] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const blocked = remove
    ? null
    : info.configuration_error ||
      (cloud && !info.cloud
        ? "Cloud transcription unavailable. Use the manual counter."
        : null);
  useEffect(() => {
    mounted.current = true;
    let timer: number | undefined;
    let interrupted = false;
    const w = wave.current
      ? WaveSurfer.create({
          container: wave.current,
          height: 64,
          waveColor: "#087766",
        })
      : null;
    const mic = w?.registerPlugin(
      RecordPlugin.create({
        scrollingWaveform: true,
        renderRecordedAudio: false,
      }),
    );
    recorder.current = mic ?? null;
    mic?.on("record-start", () => {
      interrupted = false;
      setElapsed(0);
      setStatus("Recording");
      timer = window.setTimeout(
        () => mic.stopRecording(),
        (info.max_seconds - 0.5) * 1000,
      );
    });
    mic?.on("record-progress", (ms) => setElapsed(Math.floor(ms / 1000)));
    mic?.on("record-ended-externally", () => {
      interrupted = true;
    });
    mic?.on("record-end", (blob) => {
      clearTimeout(timer);
      monitor.current?.();
      monitor.current = null;
      const send = sendOnStop.current;
      sendOnStop.current = null;
      if (!mounted.current) return;
      mic.stopMic();
      if (interrupted || !blob.size) {
        setError(
          new Error(
            interrupted
              ? "Microphone disconnected. Reconnect it and record again."
              : "No audio was captured. Try recording again.",
          ),
        );

        setBusy(false);
        setStatus("Recording failed");
        return;
      }
      if (send) {
        send(blob);
        return;
      }
      if (enroll) setCandidate(blob);
      else setClips((old) => [...old, blob]);
      setBusy(false);
      setStatus("Recorded");
    });
    const initial =
      live && !blocked
        ? window.setTimeout(() => begin.current?.click(), 0)
        : undefined;
    return () => {
      clearTimeout(initial);
      monitor.current?.();
      monitor.current = null;
      mounted.current = false;
      sendOnStop.current = null;
      clearTimeout(timer);
      mic?.stopMic();
      w?.destroy();
    };
  }, [info.max_seconds, enroll, blocked, live]);
  async function start() {
    setBusy(true);
    setError(null);
    setText("");
    show(null);
    setStatus("Opening microphone");
    try {
      const mic = recorder.current!;
      const stream = order ? await mic.startMic() : null;
      if (!mounted.current) return;
      await mic.startRecording();
      if (stream && !guided && mounted.current && mic.isRecording()) {
        try {
          monitor.current = monitorPause(stream, () => {
            if (!mounted.current || !mic.isRecording()) return;
            sendOnStop.current = (clip) => void submit([clip]);
            mic.stopRecording();
          });
        } catch {
          /* Manual stop remains available without a Web Audio analyser. */
        }
      }
    } catch {
      recorder.current?.stopMic();
      if (!mounted.current) return;
      setError(
        new Error("Check microphone permission and use localhost or HTTPS."),
      );
      setBusy(false);
      setStatus("Error");
    }
  }
  async function acceptRecording() {
    if (!consent || !candidate || busy) return;
    setBusy(true);
    setError(null);
    setStatus("Checking recording");
    try {
      const form = new FormData();
      form.append("audio", candidate, "recording");
      const { speech_seconds } = await api<{ speech_seconds: number }>(
        profile + "/sample",
        "POST",
        form,
        undefined,
        { "X-Enrollment-Consent": "yes" },
      );
      if (!mounted.current) return;
      setClips((old) => [...old, candidate]);
      setSpeechSeconds((old) => old + speech_seconds);
      setCandidate(null);
      setStatus(
        clips.length === 2
          ? "All recordings accepted"
          : "Ready for the next sentence",
      );
    } catch (e) {
      setError(
        e instanceof Error ? e : new Error("Could not check the recording."),
      );
      setStatus("Recording needs review");
    } finally {
      setBusy(false);
    }
  }

  async function submit(recordings = clips) {
    if (enroll && (!consent || clips.length !== required)) return;
    setBusy(true);
    setError(null);
    setText("");
    order?.lock(true);
    setStatus("Processing");
    try {
      const form = new FormData();
      recordings.forEach((blob) => form.append("audio", blob, "recording"));
      if (enroll || remove) {
        const secret = password.current!.value;
        password.current!.value = "";
        const { grant_id } = await api<{ grant_id: string }>(
          "/auth/step-up",
          "POST",
          { password: secret, resource_id: employee, action: "ManageVoice" },
        );
        if (!mounted.current) return;
        if (remove) await api(profile, "DELETE", { grant_id, confirm: true });
        else
          await api(profile, "POST", form, undefined, {
            "X-Grant-ID": grant_id,
            "X-Confirm": "yes",
            "X-Enrollment-Consent": "yes",
            "X-Pyannote-Consent": "yes",
          });
        if (enroll) {
          setSentences(selectSentences());
          setClips([]);
          setSpeechSeconds(0);
          setConsent(false);
        }
        await refresh?.();
        setStatus(remove ? "Deleted" : "Profile saved");
      } else if (!cloud) {
        setStatus("Verifying");
        const check = await api<Verification>(
          "/me/voice-test",
          "POST",
          form,
          undefined,
          { "X-Pyannote-Consent": "yes" },
        );
        show(check);
        setStatus(check.state);
      } else {
        const endpoint = "/voice/commands";
        let job = await api<Job>(endpoint, "POST", form, undefined, {
          "X-Command-ID": crypto.randomUUID(),
          "X-Transcription-Consent": "yes",
          "X-Pyannote-Consent": "yes",
          ...(order ? { "X-Interpret": "yes" } : {}),
          ...(order?.bill
            ? {
                "X-Draft-ID": order.bill.id,
                "X-Draft-Version": String(order.bill.version),
              }
            : {}),
          ...(order?.previous ? { "X-Previous-Command": order.previous } : {}),
        });
        const until = Date.now() + 200000;
        while (
          ["VERIFYING", "TRANSCRIBING", "INTERPRETING", "AUTHORIZING"].includes(
            job.state,
          )
        ) {
          setText(job.transcript ?? "");
          setStatus(
            job.verified
              ? "Verified · " + job.state.toLowerCase()
              : "Identifying speaker with pyannoteAI",
          );
          await new Promise((resolve) => setTimeout(resolve, 500));
          if (!mounted.current) return;
          if (Date.now() > until) throw new Error("Command timed out");
          job = await api<Job>(endpoint + "/" + job.command_id);
        }
        if (!mounted.current) return;
        if (order && (job.state === "REJECTED" || job.state === "REPEAT"))
          setGuided(true);
        show(job);
        setText(job.transcript ?? "");
        if (job.message) {
          setStatus(
            job.verified ? "Verified · Command failed" : "Command failed",
          );
          setError(new Error(job.message));
          return;
        }
        if (order && job.state === "COMPLETED") {
          if (!job.verified || !job.authorized)
            throw new Error("Could not verify the result.");
          if (job.draft) {
            if (
              job.draft.status !== "DRAFT" ||
              (order.bill && order.bill.id !== job.draft.id)
            )
              throw new Error("Unexpected draft. Check the current bill.");
            order.accept(
              job.draft,
              job.command_id,
              job.transcript,
              job.credit?.customer,
            );
          }
          setStatus("Verified · Authorized");
          return;
        }
        setStatus(job.verified ? "Verified · " + job.state : job.state);
      }
    } catch (e) {
      setError(e instanceof Error ? e : new Error("Voice unavailable"));
      setStatus("Error");
    } finally {
      order?.lock(false);
      setBusy(false);
      if (!enroll) setClips([]);
    }
  }
  return (
    <article className="stack">
      <p>
        {remove
          ? "Confirm removal of your encrypted profile."
          : enroll
            ? "Read each sentence aloud at your natural pace. Aim for 10–20 seconds of speech across all three recordings."
            : cloud
              ? order
                ? guided
                  ? "Try one longer recording. Stop and send when you finish."
                  : `Say an order, ask how much Kumar owes, or ask how tea sold today. Pause to send. Verified speech goes to ${info.stt_provider} and text to OpenRouter.`
                : `Only verified audio goes to ${info.stt_provider}. Transcription only. Your bill stays unchanged.`
              : "Test a new phrase with pyannoteAI. No transcription."}
      </p>
      {blocked ? (
        <p role="alert">{blocked}</p>
      ) : (
        <>
          {enroll && (
            <>
              <label className="row">
                <input
                  type="checkbox"
                  checked={consent}
                  disabled={busy || clips.length > 0 || !!candidate}
                  onChange={(e) => setConsent(e.target.checked)}
                />
                I consent to sending my three samples to pyannoteAI to create a
                voiceprint. Kural stores the encrypted voiceprint locally. The
                provider may temporarily retain audio and job results.
              </label>
              {clips.length < required ? (
                <div className="stack voice-prompt">
                  <small>
                    Sentence {clips.length + 1} of {required}
                  </small>
                  <blockquote>{sentences[clips.length]}</blockquote>
                </div>
              ) : (
                <p>
                  Three recordings accepted · {Math.round(speechSeconds)}{" "}
                  seconds of speech
                </p>
              )}
            </>
          )}
          {!enroll && !remove && (
            <p>
              Sending shares this recording and your voiceprint with pyannoteAI
              for identification, even if the match fails. Get consent from
              everyone in range before recording.
            </p>
          )}
          {!remove && (
            <>
              <div ref={wave} className="wave" />
              {!enroll && (
                <small>
                  Use your enrollment microphone. Aim for 8–10 seconds of
                  natural speech. Maximum {info.max_seconds}s.
                  {!cloud && (
                    <blockquote>
                      “I am standing at the counter in the tea shop. I would
                      like to check that the microphone can hear my voice
                      clearly today.”
                    </blockquote>
                  )}
                  {guided && (
                    <blockquote>
                      Start with “Hello Kural, I’m speaking from the shop
                      counter. Please listen carefully to my request.” Then say
                      your order or question once.
                    </blockquote>
                  )}
                  {status === "Recording" && <b> Recording · {elapsed}s</b>}
                </small>
              )}
              {status === "Recording" ? (
                <Button
                  onClick={() => {
                    if (order)
                      sendOnStop.current = (clip) => void submit([clip]);
                    recorder.current?.stopRecording();
                  }}
                >
                  <Square />
                  {order ? "Stop and send order" : "Stop recording"}
                </Button>
              ) : (
                clips.length < required &&
                !candidate &&
                !(order && result?.authorized) && (
                  <Button
                    ref={begin}
                    onClick={start}
                    disabled={busy || (enroll && !consent)}
                  >
                    <Mic />
                    Record phrase
                  </Button>
                )
              )}
              {!enroll && clips[0] && <Playback clip={clips[0]} />}
              {candidate && (
                <div className="stack">
                  <Playback clip={candidate} />
                  <div className="row">
                    <Button
                      disabled={busy}
                      onClick={() => void acceptRecording()}
                    >
                      Use recording
                    </Button>
                    <Button
                      variant="outline"
                      disabled={busy}
                      onClick={() => {
                        setCandidate(null);
                        setError(null);
                        setStatus("Ready to re-record");
                      }}
                    >
                      Re-record
                    </Button>
                  </div>
                </div>
              )}
              {clips.length > 0 && (
                <Button
                  variant="outline"
                  disabled={busy}
                  onClick={() => {
                    setClips([]);
                    setCandidate(null);
                    setSpeechSeconds(0);
                    setConsent(false);
                    setError(null);
                    setStatus("Ready");
                  }}
                >
                  Discard recordings
                </Button>
              )}
            </>
          )}
          {clips.length === required && (
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                void submit();
              }}
            >
              {(enroll || remove) && (
                <label>
                  Confirm password
                  <input
                    type="password"
                    autoComplete="current-password"
                    ref={password}
                    required
                  />
                </label>
              )}
              <Button type="submit" disabled={busy}>
                {remove
                  ? "Confirm deletion"
                  : enroll
                    ? info.enrolled || info.needs_replacement
                      ? "Confirm replacement"
                      : "Confirm enrollment"
                    : cloud
                      ? order
                        ? "Verify and run command"
                        : `Verify and send to ${info.stt_provider}`
                      : "Verify with pyannoteAI"}
              </Button>
            </form>
          )}
          <strong role="status">{status}</strong>
          {result?.detected_seconds !== undefined && (
            <small>
              Detected {result.detected_seconds}s of speech
              {result.state === "VERIFIED" || result.verified
                ? " · Matched " + result.speech_seconds + "s"
                : ""}
            </small>
          )}
          {text && <blockquote aria-live="polite">{text}</blockquote>}
          <CommandResult
            result={result}
            next={order?.next}
            speak={!!order?.speak}
            isOrder={!!order}
            show={show}
            setStatus={setStatus}
          />
          <Problem error={error} />
        </>
      )}
    </article>
  );
}

export function CommandResult({
  next,
  result,
  speak,
  isOrder,
  show,
  setStatus,
}: {
  next?: OrderContext["next"];
  result: (Verification & Partial<Job>) | null;
  speak: boolean;
  isOrder: boolean;
  show: (value: (Verification & Partial<Job>) | null) => void;
  setStatus: (value: string) => void;
}) {
  return (
    <>
      {result?.actions && (
        <p>
          Requested ·{" "}
          {[...new Set(result.actions)]
            .map((a) => a.replaceAll("_", " "))
            .join(", ")}
        </p>
      )}
      {speak &&
        result?.can_speak &&
        result.authorized &&
        !result.draft &&
        result.command_id && (
          <SpokenReply key={result.command_id} command={result.command_id} />
        )}
      {result?.authorized === false && <p>Authorization denied</p>}
      {result?.state === "REJECTED" && (
        <p>
          Speaker not recognized. {isOrder && "Bill unchanged. "}
          {(result.detected_seconds ?? 0) < 7
            ? "Try a longer sentence. Waiting in silence won’t help."
            : "Check your microphone and try again in a quiet place with only you speaking."}
        </p>
      )}
      {result?.state === "REPEAT" && (
        <p>
          {result.verification_reason === "no_speech"
            ? "No speech detected. Check your microphone."
            : result.verification_reason === "insufficient_match"
              ? "Too little clear speech. Try a longer sentence."
              : "No unique speaker match. Try again with only you speaking."}
          {isOrder && " Bill unchanged. You can enter the order manually."}
        </p>
      )}
      {result?.authorized && result.draft && (
        <div className="stack">
          {result.draft.items.map((line) => (
            <div key={line.product_id} className="row spread">
              <span>
                {line.quantity} × {line.name}
              </span>
              <b>{money(line.line_paise)}</b>
            </div>
          ))}
          <b>{money(result.draft.total_paise)} · Awaiting payment review</b>
        </div>
      )}
      {result?.low_stock && (
        <section>
          <h3>Low inventory · {result.low_stock.length}</h3>
          {result.low_stock.length === 0 && <p>All items are above minimum.</p>}
          {result.low_stock.map((row) => (
            <p key={row.name}>
              <b>{row.name}</b> · {row.balance} {row.unit} left · minimum{" "}
              {row.minimum} {row.unit}
            </p>
          ))}
          {!!result.limited_products?.length && (
            <>
              <h3>Products affected</h3>
              {result.limited_products.map((row) => (
                <p key={row.name}>
                  {row.name} · {row.balance} servings possible
                </p>
              ))}
            </>
          )}
        </section>
      )}
      {result?.authorized && result.stock_change && next && (
        <StockReview
          change={result.stock_change}
          next={next}
          close={() => show(null)}
        />
      )}
      {result?.stock && (
        <p>
          {result.stock.name} · {result.stock.balance} {result.stock.unit}
        </p>
      )}
      {result?.authorized && result.due && (
        <h2>
          {result.due.customer} owes {money(result.due.due_paise)}
        </h2>
      )}
      {result?.authorized && result.charge && (
        <CreditReview
          continueVoice={!!next}
          change={{ ...result.charge, kind: "charge" }}
          close={() => show(null)}
          complete={(due) => {
            if (next)
              return next(due.customer + " owes " + money(due.due_paise));
            show({ state: "COMPLETED", authorized: true, due });
            setStatus("Credit recorded");
          }}
        />
      )}
      {result?.authorized && result.performance && (
        <p>
          <b>{result.performance.name}</b> · {result.performance.units} sold
          today · {money(result.performance.gross_paise)} before discounts and
          tax
        </p>
      )}
      {result?.authorized && result.sales && (
        <Diagnostics data={result.sales} />
      )}
      {result?.sales && (
        <p>
          {result.sales.bill_count} sales · {money(result.sales.total_paise)}
        </p>
      )}
      {result?.price_paise !== undefined && (
        <p>
          {result.name} · {money(result.price_paise)}
        </p>
      )}
      {next &&
        result?.authorized &&
        !result.draft &&
        !result.charge &&
        !result.stock_change && (
          <Button onClick={() => next()}>
            <Mic />
            Confirm &amp; speak next
          </Button>
        )}
    </>
  );
}

function StockReview({
  change,
  next,
  close,
}: {
  change: NonNullable<Job["stock_change"]>;
  next: OrderContext["next"];
  close: () => void;
}) {
  const cache = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      api<{ name: string; balance: number; unit: string }>(
        "/inventory/changes/" + change.id + "/confirm",
        "POST",
        { confirm: true },
      ),
    onSuccess: (item) => {
      void cache.invalidateQueries();
      next(item.name + " saved · " + item.balance + " " + item.unit);
    },
  });
  return (
    <Modal
      title={change.create ? "New inventory item" : "Add stock"}
      locked={save.isPending}
      close={close}
    >
      <h2>{change.name}</h2>
      <p>
        {change.create ? "Opening stock" : "Add"} ·{" "}
        <b>
          {change.delta} {change.unit}
        </b>
      </p>
      {!change.create && (
        <p>
          Balance · {change.opening} → {change.balance} {change.unit}
        </p>
      )}
      <p>
        Low-stock minimum · {change.minimum} {change.unit}
      </p>
      <Problem error={save.error} />
      <Button disabled={save.isPending} onClick={() => save.mutate()}>
        {save.isPending ? "Saving…" : "Confirm & speak next"}
      </Button>
    </Modal>
  );
}
