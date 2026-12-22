/** The sentence at the top of 今日: what happened last night and what to do first. */

export interface VerdictInput {
  /** 「昨夜」 on the current day, else 「12-20 夜里」. */
  when: string;
  hasData: boolean;
  hasReport: boolean;
  /** The time the report is normally there by has passed. */
  reportDue: boolean;
  done: number;
  total: number;
  comparable: boolean;
  /** Risk rows, P0–P2, not on hold. */
  fresh: number;
  open: number;
  worst: number;
  held: number;
}

/** Text and, when there is one, the part that asks for action. */
export interface Verdict {
  lead: string;
  act: string;
  tail: string;
}

export function verdict(v: VerdictInput): Verdict {
  const say = (lead: string, act = "", tail = ""): Verdict => ({ lead, act, tail });
  if (!v.hasData) return say(`${v.when}没有巡检数据`);
  if (!v.hasReport) {
    const lead = `${v.when}采集了 ${v.done}/${v.total} 台，`;
    return v.reportDue ? say(lead, "简报没有生成") : say(`${lead}简报还没生成`);
  }
  const lead = `${v.when}巡完 ${v.done}/${v.total} 台，`;
  if (v.worst > 0) return say(lead, `${v.worst} 条 P0`, " 马上处理");
  if (!v.comparable && v.open > 0) return say(`${lead}有 ${v.open} 条问题，缺前一天简报，分不出新旧`);
  if (v.fresh > 0) return say(lead, `${v.fresh} 条新问题`, "先看");
  if (v.open > 0) return say(`${lead}没有新问题，还有 ${v.open} 条没解决`);
  if (v.held > 0) return say(`${lead}没有要处理的问题，${v.held} 条已挂起`);
  return say(`${lead}没有 P0 到 P2 的问题`);
}
