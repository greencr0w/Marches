/** In-world calendar maths, matching backend/app/modules/worldcal/calendar.py. Day 0 is the first
 * day of the first month of year 1; there are no leap years. */
export interface CalMonth {
  name: string;
  days: number;
}
export interface CalShape {
  months: CalMonth[];
  weekdays: string[];
  era: string;
  first_weekday: number;
}
export interface CalParts {
  year: number;
  month: number;
  month_name: string;
  day: number;
  weekday: string;
  single_day_month: boolean;
}

export const yearLength = (c: CalShape) => c.months.reduce((n, m) => n + m.days, 0);

export function toDay(c: CalShape, year: number, month: number, day: number): number | null {
  const m = c.months[month - 1];
  if (!m || day < 1 || day > m.days || year < 1) return null;
  return (year - 1) * yearLength(c) + c.months.slice(0, month - 1).reduce((n, x) => n + x.days, 0) + day - 1;
}

export function parts(c: CalShape, n: number): CalParts {
  const ylen = yearLength(c);
  const year = Math.floor(n / ylen);
  let rest = n - year * ylen;
  let i = 0;
  while (i < c.months.length - 1 && rest >= c.months[i].days) {
    rest -= c.months[i].days;
    i++;
  }
  const wd = c.weekdays.length ? c.weekdays[(n + (c.first_weekday || 0)) % c.weekdays.length] : "";
  return { year: year + 1, month: i + 1, month_name: c.months[i].name, day: rest + 1, weekday: wd, single_day_month: c.months[i].days === 1 };
}

export function dayLabel(c: CalShape, n: number): string {
  const p = parts(c, n);
  const when = p.single_day_month ? p.month_name : `${p.day} ${p.month_name}`;
  return `${p.weekday ? `${p.weekday}, ` : ""}${when}, year ${p.year}${c.era ? ` ${c.era}` : ""}`;
}
