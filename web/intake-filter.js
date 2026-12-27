const TERM_ORDER = {
  spring: 0,
  summer: 1,
  fall: 2,
  winter: 3,
  winterSemester: 3,
  academic: 4,
  entry: 4,
  other: 5,
  semester1: 6,
  semester2: 7,
};

export function canonicalIntake(record) {
  const details = record.intakeDetails || {};
  const year = Number(details.cycleYear);
  const month = details.startMonth;
  let term = details.term || "other";
  const label = String(record.intake || details.label || "").toLowerCase();
  const semester = /^semester ([12]) (\d{4})$/.exec(label);
  if (semester && Number(semester[2]) === year) term = "semester" + semester[1];
  // Winter 2027 and the 2027/28 winter semester can coexist at one school.
  if (
    details.academicYearEnd &&
    /^winter semester \d{4}\/(?:\d{2}|\d{4})$/.test(label)
  )
    term = "winterSemester";
  if (label === "entry " + year || label === year + " entry") term = "entry";

  if (label.startsWith("academic year")) term = "academic";
  if (term === "michaelmas" || term === "fall") term = "fall";
  if (term === "other" && [8, 9, 10].includes(month)) term = "fall";
  if (term === "other" && details.academicYearEnd && !month) {
    term = "academic";
  }

  return {
    key: `${term}:${year}`,
    term,
    year,
    academicYearEnd: details.academicYearEnd || null,
  };
}

export function intakeLabel(intake, language = "en") {
  const labels = {
    en: {
      spring: "Spring",
      summer: "Summer",
      fall: "Fall",
      winter: "Winter",
      entry: "Entry",
      academic: "Academic Year",
      other: "Other",
      semester1: "Semester 1",
      semester2: "Semester 2",
    },
    zh: {
      spring: "春季",
      summer: "夏季",
      fall: "秋季",
      winter: "冬季",
      entry: "年入学",
      academic: "学年",
      other: "其他",
      semester1: "第一学期",
      semester2: "第二学期",
    },
  };
  if (
    (intake.term === "academic" || intake.term === "winterSemester") &&
    intake.academicYearEnd
  ) {
    const end = String(intake.academicYearEnd).slice(-2);
    if (intake.term === "winterSemester")
      return language === "zh"
        ? `${intake.year}/${end} 冬季学期`
        : `Winter semester ${intake.year}/${end}`;
    return language === "zh"
      ? `${intake.year}/${end} 学年`
      : `Academic Year ${intake.year}/${end}`;
  }
  return language === "zh"
    ? `${intake.year} ${labels.zh[intake.term]}`
    : `${labels.en[intake.term]} ${intake.year}`;
}

const MONTH_NAME =
  /\b(January|February|March|April|May|June|July|August|September|October|November|December)\b/i;

export function windowIntakeKey(record) {
  const label = record.intake || record.intakeDetails?.label;
  return MONTH_NAME.test(label)
    ? label.toLowerCase()
    : canonicalIntake(record).key;
}

// Keep the filter broad, but preserve months explicitly stated by the school
// on individual records. A seasonal startMonth alone is only a sorting hint.
export function windowIntakeLabel(record, language = "en") {
  const label = record.intake || record.intakeDetails?.label;
  const intake = canonicalIntake(record);
  if (!MONTH_NAME.test(label)) return intakeLabel(intake, language);
  const { startMonth, cycleYear } = record.intakeDetails || {};
  if (language !== "zh" || !startMonth || !cycleYear) return label;
  const month = `${cycleYear} 年 ${startMonth} 月`;
  const term = /\(Term ([1-4])\)$/i.exec(label);
  if (term) return `${month}（第 ${term[1]} 学期）`;
  if (/^(Spring|Summer|Autumn|Fall|Winter)\b/i.test(label))
    return `${intakeLabel(intake, language)}（${startMonth} 月）`;
  return /^[A-Za-z]+ \d{4}$/.test(label) ? month : label;
}

export function deadlineIntakeLabel(record, language) {
  const label = record.intake;
  if (language !== "zh" || !record.intakeDetails?.cycleYear) return label;
  const { cycleYear } = record.intakeDetails;
  const semester = /^Semester (II|I|[12]) (\d{4})[-/](\d{2}|\d{4})$/.exec(
    label,
  );
  if (semester && Number(semester[2]) === cycleYear) {
    const term = ["I", "1"].includes(semester[1]) ? "第一学期" : "第二学期";
    return `${cycleYear}/${semester[3].slice(-2)} ${term}`;
  }
  const period =
    /^(Term|Quarter|Session|Trimester) (One|Two|Three|Four|[1-4]) (\d{4})$/.exec(
      label,
    );
  if (period && Number(period[3]) === cycleYear) {
    const number =
      { One: 1, Two: 2, Three: 3, Four: 4 }[period[2]] || period[2];
    const unit = period[1] === "Quarter" ? "季度" : "学期";
    if (period[1] === "Trimester")
      return `${cycleYear} 年第 ${number} 学期（三学期制）`;
    return `${cycleYear} 年第 ${number} ${unit}`;
  }
  if (MONTH_NAME.test(label)) return windowIntakeLabel(record, language);
  const intake = canonicalIntake(record);
  if (
    intake.term === "winterSemester" ||
    intake.term === "entry" ||
    (intake.term === "academic" && /^\d{4}\/(?:\d{2}|\d{4})$/.test(label)) ||
    /^((Spring|Summer|Autumn|Fall|Winter)( Session)?|Semester [12]) \d{4}$/i.test(
      label,
    )
  )
    return intakeLabel(intake, language);
  return label;
}

export function compareIntakes(left, right) {
  return (
    left.year - right.year ||
    (TERM_ORDER[left.term] ?? 99) - (TERM_ORDER[right.term] ?? 99)
  );
}
