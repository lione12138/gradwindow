const TERM_ORDER = {
  spring: 0,
  summer: 1,
  fall: 2,
  winter: 3,
  academic: 4,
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
      academic: "学年",
      other: "其他",
      semester1: "第一学期",
      semester2: "第二学期",
    },
  };
  if (intake.term === "academic" && intake.academicYearEnd) {
    const end = String(intake.academicYearEnd).slice(-2);
    return language === "zh"
      ? `${intake.year}/${end} 学年`
      : `Academic Year ${intake.year}/${end}`;
  }
  return language === "zh"
    ? `${intake.year} ${labels.zh[intake.term]}`
    : `${labels.en[intake.term]} ${intake.year}`;
}

export function deadlineIntakeLabel(record, language) {
  const label = record.intake;
  if (language !== "zh" || !record.intakeDetails?.cycleYear) return label;
  const { cycleYear, startMonth } = record.intakeDetails;
  const period = /^(Term|Quarter) (One|Two|Three|Four|[1-4]) (\d{4})$/.exec(
    label,
  );
  if (period && Number(period[3]) === cycleYear) {
    const number =
      { One: 1, Two: 2, Three: 3, Four: 4 }[period[2]] || period[2];
    const unit = period[1] === "Quarter" ? "季度" : "学期";
    return `${cycleYear} 年第 ${number} ${unit}`;
  }
  // A season can have a nominal startMonth in the filter. Only print a
  // month if the programme actually named one.
  if (
    /^(January|February|March|April|May|June|July|August|September|October|November|December) \d{4}$/i.test(
      label,
    ) &&
    startMonth
  ) {
    return `${cycleYear} 年 ${startMonth} 月`;
  }
  if (/^(Spring|Summer|Autumn|Fall|Winter|Semester [12]) \d{4}$/i.test(label))
    return intakeLabel(canonicalIntake(record), language);
  return label;
}

export function compareIntakes(left, right) {
  return (
    left.year - right.year ||
    (TERM_ORDER[left.term] ?? 99) - (TERM_ORDER[right.term] ?? 99)
  );
}
