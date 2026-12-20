import { useEffect, useRef, useState } from "react";
import WaveSurfer from "wavesurfer.js";
import RecordPlugin from "wavesurfer.js/dist/plugins/record.esm.js";
import { Mic, Square } from "lucide-react";
import { api, useData, when, money, type Bill } from "./lib/api";
import { Button } from "./components/ui/button";
import { Problem, Modal } from "./shared";
import { selectSentences } from "./enrollmentSentences";

const profile = "/me/voice-profile";
type Profile = {
  enrolled: boolean;
  created_at: string | null;
  cloud: boolean;
  diarization?: boolean;
  agent: boolean;
  configuration_error: string | null;
  max_seconds: number;
};
type Verification = {
  state: string;
  speech_seconds?: number;
  stopped_at?: "VERIFYING" | "DIARIZING";
};
type Job = Verification & {
  command_id: string;
  verified: boolean;
  speaker_path?: "local" | "local_fallback" | "pyannote";
  message?: string;
  transcript?: string;
  actions?: string[];
  authorized?: boolean;
  draft?: Bill;
  stock?: { name: string; balance: number; unit: string };
  sales?: { bill_count: number; total_paise: number };
  name?: string;
  price_paise?: number;
};
type Mode = "Enroll" | "Test locally" | "Transcribe" | "Delete";

export function Voice({
  employee,
  shift,
}: {
  employee: string;
  shift: boolean;
}) {
  const info = useData<Profile>(profile);
  const [mode, choose] = useState<Mode>("Enroll");
  const data = info.data;
  if (!data)
    return info.error ? (
      <Problem error={info.error} />
    ) : (
      <p>Loading profile…</p>
    );
  const modes: Mode[] = ["Enroll"];
  if (data.enrolled) {
    modes.push("Test locally");
    if (shift) modes.push("Transcribe");
    modes.push("Delete");
  }
  return (
    <section className="records stack voice">
      <h1>Voice profile</h1>
      <p>
        {data.created_at
          ? "Enrolled · " + when(data.created_at)
          : "Set up local speaker verification"}
      </p>
      <div className="row" style={{ flexWrap: "wrap" }}>
        {modes.map((m) => (
          <Button
            key={m}
            aria-pressed={mode === m}
            variant={mode === m ? "default" : "outline"}
            onClick={() => choose(m)}
          >
            {m === "Enroll" && data.enrolled ? "Replace" : m}
          </Button>
        ))}
      </div>
      <Recorder
        key={mode}
        mode={mode}
        info={data}
        employee={employee}
        refresh={async () => {
          await info.refetch();
          choose("Enroll");
        }}
      />
    </section>
  );
}

type OrderContext = {
  bill: Bill | null;
  previous?: string;
  accept: (draft: Bill, command: string) => void;
  lock: (locked: boolean) => void;
};
export function VoiceOrder({
  bill,
  previous,
  accept,
  close,
}: {
  bill: Bill | null;
  previous?: string;
  accept: OrderContext["accept"];
  close: () => void;
}) {
  const info = useData<Profile>(profile);
  const [locked, lock] = useState(false);
  const data = info.data;
  return (
    <Modal title="Voice order" close={close} locked={locked}>
      {info.error ? (
        <Problem error={info.error} />
      ) : !data ? (
        <p>Checking voice profile…</p>
      ) : !data.enrolled ? (
        <p>
          Enroll your voice in Voice before placing orders. Manual billing is
          available.
        </p>
      ) : !data.agent ? (
        <p role="alert">Agent unavailable. Use the manual counter.</p>
      ) : (
        <Recorder
          mode="Transcribe"
          info={data}
          order={{ bill, previous, accept, lock }}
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
      setStatus("Recording");
      timer = window.setTimeout(
        () => mic.stopRecording(),
        (info.max_seconds - 0.5) * 1000,
      );
    });
    mic?.on("record-ended-externally", () => {
      interrupted = true;
    });
    mic?.on("record-end", (blob) => {
      clearTimeout(timer);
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
      if (enroll) setCandidate(blob);
      else setClips((old) => [...old, blob]);
      setBusy(false);
      setStatus("Recorded");
    });
    return () => {
      mounted.current = false;
      clearTimeout(timer);
      mic?.stopMic();
      w?.destroy();
    };
  }, [info.max_seconds, enroll, blocked]);
  async function start() {
    setBusy(true);
    setError(null);
    setText("");
    show(null);
    setStatus("Opening microphone");
    try {
      await recorder.current!.startRecording();
    } catch {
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

  async function submit() {
    if (enroll && (!consent || clips.length !== required)) return;
    setBusy(true);
    setError(null);
    setText("");
    order?.lock(true);
    setStatus("Processing");
    try {
      const form = new FormData();
      clips.forEach((blob) => form.append("audio", blob, "recording"));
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
        const check = await api<Verification>("/me/voice-test", "POST", form);
        show(check);
        setStatus(check.state);
      } else {
        const endpoint = "/voice/commands";
        let job = await api<Job>(endpoint, "POST", form, undefined, {
          "X-Command-ID": crypto.randomUUID(),
          "X-Transcription-Consent": "yes",
          ...(info.diarization ? { "X-Diarization-Consent": "yes" } : {}),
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
          [
            "VERIFYING",
            "DIARIZING",
            "TRANSCRIBING",
            "INTERPRETING",
            "AUTHORIZING",
          ].includes(job.state)
        ) {
          setText(job.transcript ?? "");
          setStatus(
            job.state === "DIARIZING"
              ? "Separating speakers"
              : job.verified
                ? "Verified · " + job.state.toLowerCase()
                : "Verifying speaker",
          );
          await new Promise((resolve) => setTimeout(resolve, 500));
          if (!mounted.current) return;
          if (Date.now() > until) throw new Error("Command timed out");
          job = await api<Job>(endpoint + "/" + job.command_id);
        }
        if (!mounted.current) return;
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
            order.accept(job.draft, job.command_id);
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
                ? "Verified audio goes to Smallest AI and the transcript to OpenRouter. Review the bill before payment."
                : "Only verified audio goes to Smallest AI. Transcription only. Your bill stays unchanged."
              : "Check a new phrase locally. No cloud upload."}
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
                I consent to local processing of my recordings and storage of my
                encrypted speaker profile. Recordings are discarded.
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
          {cloud && info.diarization && (
            <p>
              Sending this command allows pyannoteAI to process the verified
              recording for speaker separation. Record only with the consent of
              everyone in range.
            </p>
          )}
          {!remove && (
            <>
              <div ref={wave} className="wave" />
              {!enroll && (
                <small>
                  Speak naturally for 4–6 seconds using the same microphone as
                  enrollment. For example, “Please add two teas, one coffee and
                  three vadai to this bill.” Maximum {info.max_seconds}s.
                </small>
              )}
              {status === "Recording" ? (
                <Button onClick={() => recorder.current?.stopRecording()}>
                  <Square />
                  Stop recording
                </Button>
              ) : (
                clips.length < required &&
                !candidate && (
                  <Button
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
                    ? info.enrolled
                      ? "Confirm replacement"
                      : "Confirm enrollment"
                    : cloud
                      ? order
                        ? "Verify and run command"
                        : "Verify and send to Smallest AI"
                      : "Verify locally"}
              </Button>
            </form>
          )}
          <strong role="status">{status}</strong>
          {result?.speech_seconds !== undefined && (
            <small>Detected {result.speech_seconds}s of speech</small>
          )}
          {text && <blockquote>{text}</blockquote>}
          {result?.actions && (
            <p>
              Requested ·{" "}
              {[...new Set(result.actions)]
                .map((a) => a.replaceAll("_", " "))
                .join(", ")}
            </p>
          )}
          {result?.speaker_path === "local_fallback" && (
            <p>Speaker separation unavailable. Used local verification.</p>
          )}
          {result?.authorized === false && <p>Authorization denied</p>}
          {result?.state === "REJECTED" && (
            <p>Speaker not recognized. Bill unchanged.</p>
          )}
          {result?.state === "REPEAT" && (
            <p>
              {result.stopped_at === "DIARIZING"
                ? "Couldn’t isolate one matching speaker. Try again with only you speaking."
                : "Local speaker match uncertain. No audio was uploaded. Try a longer sentence in a quiet spot. If this persists, check your microphone and test locally in Voice."}
              {order && " Bill unchanged. You can enter the order manually."}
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
          {result?.stock && (
            <p>
              {result.stock.name} · {result.stock.balance} {result.stock.unit}
            </p>
          )}
          {result?.sales && (
            <p>
              {result.sales.bill_count} sales ·{" "}
              {money(result.sales.total_paise)}
            </p>
          )}
          {result?.price_paise !== undefined && (
            <p>
              {result.name} · {money(result.price_paise)}
            </p>
          )}
          <Problem error={error} />
        </>
      )}
    </article>
  );
}
