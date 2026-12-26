"use client";

import Image from "next/image";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { apiClient } from "@/lib/api-client";
import type { EventCompletionPreviewResponse, EventCompletionResponse } from "@/types";

type Props = {
  eventId: string;
  title: string;
  preview: EventCompletionPreviewResponse | null;
  onClose: () => void;
  onCompleted: (result: EventCompletionResponse) => void;
};

type Signature = {
  uploadUrl: string;
  apiKey: string;
  timestamp: number;
  signature: string;
  folder: string;
};

const formats: Record<string, string> = {
  "image/jpeg": "jpg",
  "image/png": "png",
  "image/webp": "webp",
};

async function uploadImage(file: File) {
  const { data: signed } = await apiClient.post<Signature>("/media/signed-upload", {
    asset_type: "EVENT_COVER",
    file_format: formats[file.type],
  });
  const body = new FormData();
  body.append("file", file);
  body.append("api_key", signed.apiKey);
  body.append("timestamp", String(signed.timestamp));
  body.append("signature", signed.signature);
  body.append("folder", signed.folder);
  const response = await fetch(signed.uploadUrl, {
    method: "POST", body, credentials: "omit", signal: AbortSignal.timeout(90000),
  });
  if (!response.ok) throw new Error("Image upload failed. Check the image and try again.");
  const { public_id, secure_url, format, bytes, width, height } = await response.json();
  const { data } = await apiClient.post<{ id: string }>("/media/assets", {
    public_id, secure_url, format, bytes, width, height, asset_type: "EVENT_COVER",
  });
  return data.id;
}

export function CompletionDialog({ eventId, title, preview, onClose, onCompleted }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [description, setDescription] = useState("");
  const [image, setImage] = useState<{ file: File; url: string } | null>(null);
  const [assetId, setAssetId] = useState<string | null>(null);
  const [progress, setProgress] = useState("");
  const [error, setError] = useState("");
  const busy = Boolean(progress);

  useEffect(() => {
    const modal = dialog.current!;
    modal.showModal();
    return () => modal.close();
  }, []);

  useEffect(() => {
    if (image) return () => URL.revokeObjectURL(image.url);
  }, [image]);

  function chooseImage(file?: File) {
    setError("");
    setAssetId(null);
    setImage(null);
    if (!file) return;
    if (!formats[file.type] || !file.size || file.size > 10 * 1024 * 1024) {
      setError("Choose a JPG, PNG or WebP image up to 10 MB.");
      return;
    }
    setImage({ file, url: URL.createObjectURL(file) });
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy || !image || !description.trim()) return;
    setError("");
    try {
      setProgress("Uploading image...");
      const id = assetId ?? await uploadImage(image.file);
      setAssetId(id);
      setProgress("Completing event...");
      const { data } = await apiClient.post<EventCompletionResponse>(
        `/events/${eventId}/complete-and-award`,
        { event_description: description.trim(), event_image_id: id },
        { timeoutMs: 90000 }
      );
      onCompleted(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not complete the event. Try again.");
      setProgress("");
    }
  }

  return (
    <dialog ref={dialog} aria-labelledby="completion-title"
      onCancel={(e) => busy ? e.preventDefault() : onClose()}
      className="m-auto max-h-[90dvh] w-[calc(100%_-_2rem)] max-w-lg overflow-y-auto rounded-2xl bg-white text-charcoal-900 shadow-xl backdrop:bg-black/60">
      <form onSubmit={submit} className="space-y-5 p-5 sm:p-7">
        <header>
          <p className="mb-1 text-xs font-bold uppercase tracking-wider text-amber-800">Event recap</p>
          <h2 id="completion-title" className="text-xl font-bold">Complete {title}</h2>
          <p className="mt-2 text-sm text-stone-600">
            {preview && <strong>{preview.total_points_to_award} points &middot; {preview.thank_you_recipients_count} thank-you emails. </strong>}
            Attendees who opted in will receive a personal LinkedIn draft below their thank-you message.
            Only they can publish it.
          </p>
        </header>
        <fieldset disabled={busy} className="space-y-4">
          <div>
            <label htmlFor="recap" className="text-sm font-semibold">Event description</label>
            <textarea id="recap" required rows={4} maxLength={900} value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="How did the event run? What did participants do, and what changed as a result?"
              className="mt-1 w-full rounded-lg border border-stone-300 p-3 text-sm focus:ring-2 focus:ring-amber-400" />
            <div className="flex justify-between gap-3 text-xs text-stone-600">
              <span>Use public wording. Leave out names and private details.</span>
              <span>{description.length}/900</span>
            </div>
          </div>
          <div>
            <label htmlFor="recap-photo" className="text-sm font-semibold">Event image</label>
            <input type="file" id="recap-photo" required accept="image/jpeg,image/png,image/webp"
              onChange={(e) => chooseImage(e.target.files?.[0])}
              className="my-2 block w-full rounded-lg border border-dashed border-stone-300 p-3 text-xs file:mr-3 file:rounded-md file:bg-amber-100 file:px-3 file:py-2 file:font-semibold" />
            {image ? (
              <Image src={image.url} alt="Selected event image" unoptimized width={480} height={240}
                className="max-h-44 w-full rounded-lg bg-stone-50 object-contain" />
            ) : <p className="text-xs text-stone-600">JPG, PNG or WebP up to 10 MB.</p>}
          </div>
          <label className="flex items-start gap-2 text-sm">
            <input key={image?.url ?? "empty"} type="checkbox" required className="mt-1 accent-amber-500" />
            I have permission to share this image publicly, including consent from anyone pictured.
          </label>
        </fieldset>
        {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
        <footer className="flex items-center justify-end gap-3 border-t border-stone-200 pt-4">
          <button type="button" disabled={busy} onClick={onClose}
            className="px-3 py-2 text-sm font-semibold">Cancel</button>
          <button type="submit" disabled={busy || !description.trim() || !image}
            className="rounded-lg bg-[#F5B817] px-4 py-3 text-sm font-bold hover:bg-[#E5A800] disabled:opacity-50">
            {progress || "Complete and award points"}
          </button>
        </footer>
      </form>
    </dialog>
  );
}
