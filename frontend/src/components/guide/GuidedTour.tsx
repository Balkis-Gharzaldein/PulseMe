"use client";

import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Compass, X } from "lucide-react";
import { useI18n } from "@/lib/i18n/LocaleProvider";

const TOUR_KEY = "pulseme_tour_done_v1";

const STEP_TARGETS = ["search", "keywords", "sources", "action"];

function tourDone(): boolean {
  try {
    return window.localStorage.getItem(TOUR_KEY) === "1";
  } catch {
    return false;
  }
}

export function markTourDone() {
  try {
    window.localStorage.setItem(TOUR_KEY, "1");
  } catch {
    // storage can be unavailable
  }
}

export function shouldOfferTour(): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  return !tourDone();
}

export function GuidedTour({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { messages } = useI18n();
  const [step, setStep] = useState(0);
  const steps = messages.tourSteps;
  const lastStep = steps.length - 1;

  useEffect(() => {
    if (!open) {
      setStep(0);
    }
  }, [open]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const target = STEP_TARGETS[step];
    if (!target) {
      return;
    }
    const element = document.getElementById(target);
    if (!element) {
      return;
    }
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    element.scrollIntoView({
      behavior: reduced ? "auto" : "smooth",
      block: "center",
    });
  }, [open, step]);

  if (!open) {
    return null;
  }

  const finish = () => {
    markTourDone();
    onClose();
  };

  const next = () => {
    if (step >= lastStep) {
      finish();
      return;
    }
    setStep((value) => value + 1);
  };

  const back = () => {
    setStep((value) => Math.max(0, value - 1));
  };

  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-4 z-[60] flex justify-center px-4 sm:bottom-6">
      <div className="tour-card glass pointer-events-auto w-full max-w-md rounded-[26px] p-4 sm:p-5">
        <div className="flex items-start gap-3">
          <span
            className="squircle inline-flex h-10 w-10 shrink-0 items-center justify-center"
            style={{ background: "var(--teal-soft)", color: "var(--teal)" }}
          >
            <Compass size={19} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[0.66rem] font-bold uppercase tracking-[0.2em] text-[color:var(--teal)]">
                {messages.tourBadge} · {step + 1}/{steps.length}
              </span>
              <button
                type="button"
                onClick={finish}
                className="tap inline-flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-white/80"
                aria-label={messages.tourSkip}
              >
                <X size={15} />
              </button>
            </div>
            <p className="mt-1.5 text-[0.92rem] font-semibold leading-6 text-[color:var(--navy)]">
              {steps[step]}
            </p>
          </div>
        </div>

        <div className="mt-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-1.5" aria-hidden="true">
            {steps.map((_, index) => (
              <span
                key={index}
                className="h-1.5 rounded-full transition-all duration-300"
                style={{
                  width: index === step ? 18 : 6,
                  background: index === step ? "var(--teal)" : "#d7dfe9",
                }}
              />
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            {step > 0 ? (
              <button type="button" onClick={back} className="btn-ghost h-9 px-3 text-[0.78rem]">
                <ArrowLeft size={14} className="rtl:rotate-180" />
                {messages.tourBack}
              </button>
            ) : (
              <button type="button" onClick={finish} className="btn-ghost h-9 px-3 text-[0.78rem]">
                {messages.tourSkip}
              </button>
            )}
            <button type="button" onClick={next} className="btn-primary h-9 px-4 text-[0.8rem]">
              {step >= lastStep ? messages.tourDone : messages.tourNext}
              <ArrowRight size={14} className="rtl:rotate-180" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
