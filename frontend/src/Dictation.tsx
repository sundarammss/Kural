import { useEffect, useEffectEvent, useState } from "react";
import { useSession } from "./lib/api";
import { Button } from "./components/ui/button";
import { CommandResult, type Job, type OrderContext } from "./Voice";
import { Modal } from "./shared";

export function Dictation({
  close,
  next,
  notice,
  seconds,
  bill,
  previous,
  accept,
  speak,
}: Omit<OrderContext, "lock"> & {
  close: () => void;
  seconds: number;
}) {
  const [result, show] = useState<(Partial<Job> & { state: string }) | null>(
    null,
  );
  const [processing, lock] = useState(false);
  const acceptDraft = useEffectEvent(accept);
  const draftId = bill?.id;
  const version = bill?.version;
  const [text, setText] = useState("");
  const [status, setStatus] = useState("Starting microphone…");
  const [stop, setStop] = useState<(() => void) | null>(null);
  const [done, setDone] = useState(false);
  const [attempt, restart] = useState(0);
  useEffect(() => {
    let ended = false;
    let stream: MediaStream | undefined;
    let ctx: AudioContext | undefined;
    let socket: WebSocket | undefined;
    let timer: number | undefined;
    let capture: AudioWorkletNode | undefined;
    function release() {
      clearTimeout(timer);
      if (capture) capture.port.onmessage = null;
      stream?.getTracks().forEach((t) => t.stop());
      if (ctx && ctx.state !== "closed") void ctx.close();
    }
    function finish(message?: string) {
      if (ended) return;
      ended = true;
      release();
      socket?.close();
      if (message) {
        lock(false);
        setStop(null);
        setDone(true);
        setStatus(message);
      }
    }
    async function start() {
      show(null);
      setText("");
      setDone(false);
      setStatus("Starting microphone…");
      try {
        const token = useSession.getState().user?.access_token;
        if (!token) return finish("Sign in again.");
        ctx = new AudioContext({ sampleRate: 16000 });
        await ctx.resume();
        if (ended) return;
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { channelCount: 1 },
        });
        if (ended) {
          release();
          return;
        }
        await ctx.audioWorklet.addModule("/pcm.js");
        if (ended) return;
        capture = new AudioWorkletNode(ctx, "dictation-pcm", {
          numberOfOutputs: 0,
        });
        const ws = new WebSocket(
          (location.protocol === "https:" ? "wss" : "ws") +
            "://" +
            location.host +
            "/api/v1/voice/dictation",
        );
        socket = ws;
        const pending: ArrayBuffer[] = [];
        let stopping = false;
        function endAudio() {
          if (stopping || ended) return;
          stopping = true;
          release();
          setStop(null);
          lock(true);
          setStatus("Finishing transcription…");
          if (ws.readyState === WebSocket.OPEN) ws.send("stop");
        }
        ws.onopen = () => {
          ws.send(
            JSON.stringify({
              token,
              consent: true,
              interpret: true,
              draft_id: draftId,
              version,
              previous,
            }),
          );
          for (const chunk of pending) ws.send(chunk);
          pending.length = 0;
          if (stopping) ws.send("stop");
        };
        ws.onmessage = (event) => {
          if (ended) return;
          const data = JSON.parse(event.data);
          if (data.error) finish(data.error);
          else if (data.transcript) {
            setText(data.transcript);
            setStatus("Interpreting command…");
          } else if (data.job) {
            const job: Job = data.job;
            if (
              job.state !== "COMPLETED" ||
              !job.authorized ||
              job.speaker_path !== "free"
            )
              return finish("Command not authorized.");
            if (
              job.draft &&
              (job.draft.status !== "DRAFT" ||
                (draftId && draftId !== job.draft.id))
            )
              return finish("Unexpected bill. Refresh the counter.");
            show(job);
            finish("Free mode · Authorized");
            if (job.draft)
              acceptDraft(
                job.draft,
                job.command_id,
                job.transcript,
                job.credit?.customer,
              );
          } else if (data.partial) setText(data.partial);
        };
        ws.onclose = () => finish("Connection lost. Try again.");
        ws.onerror = () => finish("Cannot connect to transcription.");
        capture.port.onmessage = ({ data }) => {
          if (ended || stopping) return;
          if (ws.readyState === WebSocket.OPEN) ws.send(data);
          else if (ws.readyState === WebSocket.CONNECTING) pending.push(data);
        };
        stream.getAudioTracks()[0].onended = () =>
          finish("Microphone disconnected.");
        ctx.createMediaStreamSource(stream).connect(capture);
        setStatus("Listening · Live transcript");
        setStop(() => endAudio);
        timer = window.setTimeout(endAudio, seconds * 1000 - 100);
      } catch {
        finish(
          "Microphone unavailable. Check permissions and use localhost or HTTPS.",
        );
      }
    }
    const init = window.setTimeout(() => void start(), 0);
    return () => {
      clearTimeout(init);
      finish();
    };
  }, [attempt, seconds, draftId, version, previous]);
  return (
    <Modal title="Free mode" close={close} locked={processing}>
      {notice && <strong role="status">{notice}</strong>}
      <p>Speaker unchecked · Using your shift permissions</p>
      <p role="status">{status}</p>
      {text && <blockquote aria-live="polite">{text}</blockquote>}
      <CommandResult
        result={result}
        next={next}
        show={show}
        speak={speak}
        isOrder
        setStatus={setStatus}
      />
      {stop && <Button onClick={stop}>Stop and send</Button>}
      {done && !result?.authorized && (
        <Button onClick={() => restart((n) => n + 1)}>Speak again</Button>
      )}
      <Button disabled={processing} onClick={close}>
        Back to bill
      </Button>
    </Modal>
  );
}
