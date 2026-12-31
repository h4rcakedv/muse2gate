import { useEffect, useState } from "react";
import { Clock, Contrast, Monitor, Moon, RotateCcw, Sun } from "lucide-react";
import { Popover, RadioGroup } from "radix-ui";
import { Button } from "@/components/motion/button/base";
import {
  ACCENT_PRESETS,
  HERO_THEMES,
  type HeroThemePreference,
  type useTheme,
} from "@/hooks/use-theme";
import { m2t } from "@/lib/language";

export function ThemeSwitcher({
  theme,
  setTheme,
  resolvedTheme,
  toggleDarkMode,
  heroTheme,
  activeHero,
  setHeroTheme,
  accentHex,
  setAccentColor,
}: ReturnType<typeof useTheme>) {
  const dark = resolvedTheme === "dark";
  const toggleLabel = dark ? m2t("switchToLight") : m2t("switchToDark");
  const ToggleIcon = dark ? Sun : Moon;
  const [hexDraft, setHexDraft] = useState(accentHex || "#6E1F2A");
  const [hexInvalid, setHexInvalid] = useState(false);

  useEffect(() => {
    if (accentHex) setHexDraft(accentHex);
  }, [accentHex]);

  const modes = [
    { id: "light", label: m2t("themeLight"), icon: Sun },
    { id: "dark", label: m2t("themeDark"), icon: Moon },
    { id: "system", label: m2t("themeSystem"), icon: Monitor },
  ] as const;

  function applyHex(raw: string) {
    setHexDraft(raw);
    if (raw.trim() === "") {
      setHexInvalid(false);
      setAccentColor("");
      return;
    }
    const ok = setAccentColor(raw);
    setHexInvalid(!ok && raw.replace("#", "").length >= 6);
  }

  return (
    <div className="theme-switcher">
      <Button variant="ghost" size="icon" title={toggleLabel} aria-label={toggleLabel} onClick={toggleDarkMode}>
        <ToggleIcon size={17} aria-hidden="true" />
      </Button>
      <Popover.Root>
        <Popover.Trigger asChild>
          <Button variant="ghost" size="icon" title={m2t("appearance")} aria-label={m2t("appearance")}>
            <Contrast size={17} aria-hidden="true" />
          </Button>
        </Popover.Trigger>
        <Popover.Portal>
          <Popover.Content className="theme-popover menu-surface" aria-label={m2t("appearance")} align="end" sideOffset={8} collisionPadding={10}>
            <div className="theme-section">
              <span className="theme-section-label">{m2t("displayMode")}</span>
              <RadioGroup.Root className="theme-modes" aria-label={m2t("displayMode")} value={theme} onValueChange={setTheme}>
                {modes.map(({ id, label, icon: Icon }) => (
                  <RadioGroup.Item key={id} value={id}>
                    <Icon size={15} aria-hidden="true" />{label}
                  </RadioGroup.Item>
                ))}
              </RadioGroup.Root>
            </div>

            <div className="theme-section">
              <span className="theme-section-label">
                Tema Hero {heroTheme === "auto" ? `(otomatis: ${HERO_THEMES.find((h) => h.id === activeHero)?.label})` : ""}
              </span>
              <div className="hero-theme-grid" role="group" aria-label="Tema hero">
                <button
                  type="button"
                  className="hero-theme-chip"
                  data-selected={heroTheme === "auto"}
                  onClick={() => setHeroTheme("auto" as HeroThemePreference)}
                >
                  <Clock size={12} aria-hidden="true" />
                  <span>Otomatis</span>
                </button>
                {HERO_THEMES.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className="hero-theme-chip"
                    data-selected={heroTheme === item.id}
                    title={item.hours}
                    onClick={() => setHeroTheme(item.id)}
                  >
                    <span className="hero-swatch" style={{ background: item.gradient }} aria-hidden="true" />
                    <span>{item.label}</span>
                  </button>
                ))}
              </div>
            </div>

            <div className="theme-section">
              <div className="theme-section-head">
                <span className="theme-section-label">Warna Aksen</span>
                {accentHex && (
                  <button
                    type="button"
                    className="theme-reset-btn"
                    onClick={() => { setAccentColor(""); setHexInvalid(false); setHexDraft("#6E1F2A"); }}
                    title="Kembali ke warna bawaan"
                  >
                    <RotateCcw size={12} aria-hidden="true" />
                    Reset
                  </button>
                )}
              </div>
              <div className="accent-presets">
                {ACCENT_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    className="accent-dot"
                    style={{ background: preset.hex }}
                    data-selected={accentHex.toUpperCase() === preset.hex}
                    title={`${preset.label} (${preset.hex})`}
                    aria-label={`Warna aksen ${preset.label}`}
                    onClick={() => { setAccentColor(preset.hex); setHexDraft(preset.hex); setHexInvalid(false); }}
                  />
                ))}
              </div>
              <div className="accent-hex-row">
                <input
                  type="color"
                  className="accent-color-picker"
                  aria-label="Pilih warna aksen"
                  value={/^#[0-9a-f]{6}$/i.test(hexDraft) ? hexDraft : "#6E1F2A"}
                  onChange={(e) => applyHex(e.target.value)}
                />
                <input
                  type="text"
                  className="accent-hex-input technical"
                  value={hexDraft}
                  maxLength={7}
                  spellCheck={false}
                  aria-invalid={hexInvalid}
                  placeholder="#6E1F2A"
                  onChange={(e) => applyHex(e.target.value)}
                />
              </div>
            </div>
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
    </div>
  );
}
