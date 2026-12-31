import { useEffect, useLayoutEffect, useState } from "react";

export type Theme = "system" | "light" | "dark";
export type HeroThemeId = "pagi" | "siang" | "sore" | "senja" | "malam";
export type HeroThemePreference = "auto" | HeroThemeId;

export const HERO_THEMES: ReadonlyArray<{
  id: HeroThemeId;
  label: string;
  greeting: string;
  hours: string;
  accent: string;
  gradient: string;
}> = [
  {
    id: "pagi",
    label: "Pagi",
    greeting: "Selamat pagi",
    hours: "05:00 – 10:59",
    accent: "#1E7F6E",
    gradient: "linear-gradient(125deg, #165E53 0%, #2B8A78 55%, #C9A25B 100%)",
  },
  {
    id: "siang",
    label: "Siang",
    greeting: "Selamat siang",
    hours: "11:00 – 14:59",
    accent: "#1D5E96",
    gradient: "linear-gradient(125deg, #164878 0%, #2874B5 58%, #5AA6D6 100%)",
  },
  {
    id: "sore",
    label: "Sore",
    greeting: "Selamat sore",
    hours: "15:00 – 17:59",
    accent: "#B45309",
    gradient: "linear-gradient(125deg, #7C2D12 0%, #C2590A 55%, #E6A142 100%)",
  },
  {
    id: "senja",
    label: "Senja",
    greeting: "Selamat senja",
    hours: "18:00 – 19:59",
    accent: "#8A3442",
    gradient: "linear-gradient(125deg, #4C1D3D 0%, #8A3442 52%, #D47A5C 100%)",
  },
  {
    id: "malam",
    label: "Malam",
    greeting: "Selamat malam",
    hours: "20:00 – 04:59",
    accent: "#4F4698",
    gradient: "linear-gradient(125deg, #16142A 0%, #2E2A5E 58%, #5A529B 100%)",
  },
];

export const ACCENT_PRESETS = [
  { id: "arsip", label: "Arsip", hex: "#6E1F2A" },
  { id: "emerald", label: "Zamrud", hex: "#1E7F6E" },
  { id: "ocean", label: "Samudra", hex: "#1D5E96" },
  { id: "amber", label: "Senja", hex: "#B45309" },
  { id: "indigo", label: "Nila", hex: "#4F4698" },
] as const;

const themeKey = "muse2gate_theme";
const legacyThemeKey = "muse_connect_theme";
const heroKey = "muse2gate_hero_theme";
const accentKey = "muse2gate_accent_hex";
const hexPattern = /^#[0-9a-f]{6}$/i;

export function heroByHour(hour: number): HeroThemeId {
  if (hour >= 5 && hour < 11) return "pagi";
  if (hour >= 11 && hour < 15) return "siang";
  if (hour >= 15 && hour < 18) return "sore";
  if (hour >= 18 && hour < 20) return "senja";
  return "malam";
}

export function getHeroMeta(id: HeroThemeId) {
  return HERO_THEMES.find((item) => item.id === id) ?? HERO_THEMES[3];
}

function normalizeHex(value: string): string | null {
  const trimmed = value.trim();
  const candidate = trimmed.startsWith("#") ? trimmed : `#${trimmed}`;
  return hexPattern.test(candidate) ? candidate.toUpperCase() : null;
}

function readPreference(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function savePreference(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Storage may be blocked. Keep the selection for this session.
  }
}

function removePreference(key: string) {
  try {
    localStorage.removeItem(key);
  } catch {
    // Ignore storage errors.
  }
}

function isHeroPref(value: string | null): value is HeroThemePreference {
  return value === "auto" || HERO_THEMES.some((item) => item.id === value);
}

export function useTheme() {
  const [theme, updateTheme] = useState<Theme>(() => {
    const saved = readPreference(themeKey) ?? readPreference(legacyThemeKey);
    return saved === "light" || saved === "dark" ? saved : "system";
  });
  const [heroPref, updateHeroPref] = useState<HeroThemePreference>(() => {
    const saved = readPreference(heroKey);
    return isHeroPref(saved) ? saved : "auto";
  });
  const [accentHex, updateAccentHex] = useState<string>(() => {
    const saved = readPreference(accentKey);
    return (saved && normalizeHex(saved)) || "";
  });
  const [hour, setHour] = useState(() => new Date().getHours());
  const [scheme] = useState(() => matchMedia("(prefers-color-scheme: dark)"));
  const [systemDark, setSystemDark] = useState(scheme.matches);
  const resolvedTheme = theme === "system" ? (systemDark ? "dark" : "light") : theme;
  const activeHero: HeroThemeId = heroPref === "auto" ? heroByHour(hour) : heroPref;

  useEffect(() => {
    const timer = window.setInterval(() => setHour(new Date().getHours()), 60_000);
    return () => window.clearInterval(timer);
  }, []);

  useLayoutEffect(() => {
    const onChange = () => setSystemDark(scheme.matches);
    scheme.addEventListener("change", onChange);
    return () => scheme.removeEventListener("change", onChange);
  }, [scheme]);

  useLayoutEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", resolvedTheme === "dark");
    root.style.colorScheme = resolvedTheme;
    root.dataset.hero = activeHero;
    if (accentHex) {
      root.dataset.customAccent = "true";
      root.style.setProperty("--custom-accent", accentHex);
    } else {
      delete root.dataset.customAccent;
      root.style.removeProperty("--custom-accent");
    }
  }, [resolvedTheme, activeHero, accentHex]);

  function setTheme(next: Theme) {
    updateTheme(next);
    savePreference(themeKey, next);
  }

  function setHeroTheme(next: HeroThemePreference) {
    updateHeroPref(next);
    savePreference(heroKey, next);
  }

  function setAccentColor(next: string) {
    if (!next.trim()) {
      updateAccentHex("");
      removePreference(accentKey);
      return true;
    }
    const normalized = normalizeHex(next);
    if (!normalized) return false;
    updateAccentHex(normalized);
    savePreference(accentKey, normalized);
    return true;
  }

  return {
    theme,
    setTheme,
    resolvedTheme,
    heroTheme: heroPref,
    activeHero,
    setHeroTheme,
    accentHex,
    setAccentColor,
    toggleDarkMode: () => setTheme(resolvedTheme === "dark" ? "light" : "dark"),
  };
}
