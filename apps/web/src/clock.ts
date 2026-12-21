/** Mirrors synapse_domain.clock: tick 0 is 06:00 IST on day 1, 12 ticks per hour, 288 per day. */
export const TICKS_PER_HOUR = 12;
export const TICKS_PER_DAY = 288;
const START = 6 * TICKS_PER_HOUR;

export interface Clock { day: number; hour: number; minute: number; hours: number; isDay: boolean; phase: Phase; label: string; daylight: number }
export type Phase = "sleep" | "wake" | "work" | "lunch" | "commute" | "evening";

export function clockAt(tick: number): Clock {
  const t = tick + START;
  const minutes = (t % TICKS_PER_DAY) * 5;
  const hour = Math.floor(minutes / 60), minute = minutes % 60;
  const hours = minutes / 60;
  const h10 = Math.floor(minutes / 6);
  const phase: Phase = h10 >= 210 || h10 < 55 ? "sleep" : h10 < 65 ? "wake" : h10 >= 125 && h10 < 135 ? "lunch" : h10 < 175 ? "work" : h10 < 185 ? "commute" : "evening";
  // 0 at night .. 1 at midday, smooth across dawn (05:30-07:00) and dusk (17:30-19:00)
  const ramp = (x: number, a: number, b: number) => Math.min(1, Math.max(0, (x - a) / (b - a)));
  const s = (v: number) => v * v * (3 - 2 * v);
  const daylight = s(ramp(hours, 5.5, 7)) * (1 - s(ramp(hours, 17.5, 19)));
  const ampm = hour % 12 === 0 ? 12 : hour % 12;
  return {
    day: Math.floor(t / TICKS_PER_DAY) + 1, hour, minute, hours, isDay: hours >= 6 && hours < 18, phase, daylight,
    label: `${ampm}:${String(minute).padStart(2, "0")} ${hour < 12 ? "AM" : "PM"} IST`,
  };
}
