"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { dictionaries, isLocale, type Locale, type Messages } from "./dictionary";

type Direction = "rtl" | "ltr";

type I18nContextValue = {
  locale: Locale;
  dir: Direction;
  messages: Messages;
  setLocale: (locale: Locale) => void;
  toggleLocale: () => void;
};

const STORAGE_KEY = "pulseme_locale";

const I18nContext = createContext<I18nContextValue | null>(null);

export function LocaleProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>("ar");
  const [storageReady, setStorageReady] = useState(false);

  useEffect(() => {
    try {
      const stored = window.localStorage.getItem(STORAGE_KEY);
      if (isLocale(stored)) {
        setLocaleState(stored);
      }
    } catch {
      // storage can be unavailable
    }
    setStorageReady(true);
  }, []);

  useEffect(() => {
    const dir: Direction = locale === "ar" ? "rtl" : "ltr";
    document.documentElement.lang = locale;
    document.documentElement.dir = dir;
    if (storageReady) {
      try {
        window.localStorage.setItem(STORAGE_KEY, locale);
      } catch {
        // storage can be unavailable
      }
    }
  }, [locale, storageReady]);

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next);
  }, []);

  const toggleLocale = useCallback(() => {
    setLocaleState((current) => (current === "ar" ? "en" : "ar"));
  }, []);

  const value = useMemo<I18nContextValue>(() => {
    return {
      locale,
      dir: locale === "ar" ? "rtl" : "ltr",
      messages: dictionaries[locale],
      setLocale,
      toggleLocale,
    };
  }, [locale, setLocale, toggleLocale]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const context = useContext(I18nContext);
  if (!context) {
    throw new Error("useI18n must be used inside LocaleProvider");
  }
  return context;
}
