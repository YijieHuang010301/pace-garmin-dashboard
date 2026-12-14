"use strict";

const paceIntervals = (() => {
  const groups = [
    {id:"speed", label:"短重复", purpose:"速度与跑姿", note:"每组快而放松。充分恢复后再起跑，优先保持动作质量。", cap:.05, sessions:[
      {id:"strides", label:"加速跑", time:[15,25], sets:[4,8], basis:"relaxed", rest:"stride"},
      {id:"r200", label:"200 m", meters:200, sets:[6,10], basis:"mile", rest:"repeat200"},
      {id:"r300", label:"300 m", meters:300, sets:[4,8], basis:"mile", rest:"repeat300"},
      {id:"r400", label:"400 m", meters:400, sets:[4,6], basis:"mile", rest:"repeat400"},
    ]},
    {id:"aerobic", label:"有氧间歇", purpose:"有氧功率与 5K 节奏", note:"前几组留有余力。以同样的用力感完成最后一组。", cap:.08, sessions:[
      {id:"i400", label:"400 m", meters:400, sets:[6,12], basis:"fiveK", rest:"shortAerobic"},
      {id:"i600", label:"600 m", meters:600, sets:[5,8], basis:"aerobic", rest:"aerobic"},
      {id:"i800", label:"800 m", meters:800, sets:[4,7], basis:"aerobic", rest:"aerobic"},
      {id:"i1000", label:"1 km", meters:1000, sets:[4,6], basis:"aerobic", rest:"aerobic"},
      {id:"i1200", label:"1.2 km", meters:1200, sets:[3,5], basis:"aerobic", rest:"aerobic"},
      {id:"i3m", label:"3 分钟", time:[180,180], sets:[4,6], basis:"aerobic", rest:"aerobic"},
      {id:"i3030", label:"30/30", time:[30,30], sets:[10,16], basis:"aerobic", rest:"3030"},
      {id:"ladder", label:"距离阶梯", steps:[400,800,1200,800,400], sets:[1,1], basis:"fiveK", rest:"distanceLadder"},
    ]},
    {id:"threshold", label:"阈值巡航", purpose:"持续输出", note:"强度保持在可控制的阈值附近。每组尽量稳定，最后一组保留余力。", cap:.10, sessions:[
      {id:"t5m", label:"5 分钟", time:[300,300], sets:[3,5], basis:"threshold", rest:"threshold"},
      {id:"t1000", label:"1 km", meters:1000, sets:[3,6], basis:"threshold", rest:"threshold"},
      {id:"t1600", label:"1.6 km", meters:1600, sets:[2,4], basis:"threshold", rest:"threshold"},
      {id:"t2000", label:"2 km", meters:2000, sets:[2,4], basis:"threshold", rest:"threshold"},
      {id:"t3000", label:"3 km", meters:3000, sets:[2,3], basis:"threshold", rest:"threshold"},
    ]},
    {id:"race", label:"比赛专项", purpose:"练习目标赛事的节奏", note:"以当前能力可控地完成主段。半马与全马长组更适合已有相应长跑基础的训练周。", sessions:[
      {id:"ten1000", label:"10K · 1 km", meters:1000, sets:[4,6], basis:"tenK", rest:"tenK", cap:.14},
      {id:"ten2000", label:"10K · 2 km", meters:2000, sets:[2,3], basis:"tenK", rest:"tenKLong", cap:.14},
      {id:"half3000", label:"半马 · 3 km", meters:3000, sets:[2,3], basis:"half", rest:"half", cap:.20},
      {id:"full3000", label:"全马 · 3 km", meters:3000, sets:[2,4], basis:"marathon", rest:"marathon", cap:.24},
      {id:"full5000", label:"全马 · 5 km", meters:5000, sets:[2,3], basis:"marathon", rest:"marathon", cap:.24},
    ]},
    {id:"hill", label:"坡跑", purpose:"力量、步态与坡上用力", note:"选择坡度均匀、回程安全的路段。按时间和用力程度控制，回程走或轻松跑。", sessions:[
      {id:"hill10", label:"短坡冲", time:[8,12], sets:[4,8], basis:"hillShort", rest:"hillShort"},
      {id:"hill60", label:"45–60 秒坡跑", time:[45,60], sets:[5,8], basis:"hillHard", rest:"hillMedium"},
      {id:"hill180", label:"2–3 分钟坡跑", time:[120,180], sets:[3,5], basis:"hillSteady", rest:"hillLong"},
    ]},
    {id:"fartlek", label:"法特莱克", purpose:"在变化中保持节奏感", note:"用地形和体感调节快慢。快段可控，慢段主动放松。", sessions:[
      {id:"f60", label:"1 分钟快慢跑", time:[60,60], sets:[6,12], basis:"playHard", rest:"f60"},
      {id:"f180", label:"3 分钟快慢跑", time:[180,180], sets:[4,6], basis:"playSteady", rest:"f180"},
      {id:"fLadder", label:"时间阶梯", timeSteps:[60,120,180,120,60], sets:[1,2], basis:"playSteady", rest:"timeLadder"},
    ]},
  ];

  const efforts = {
    relaxed:"逐渐加速、快而松，最后减速",
    mile:"约英里节奏，动作轻快",
    fiveK:"约 5 公里比赛节奏",
    aerobic:"高有氧强度，组间仍能恢复",
    threshold:"稳定、可维持的阈值强度",
    tenK:"接近当前 10 公里比赛节奏",
    half:"接近可维持的半马节奏",
    marathon:"接近可维持的马拉松节奏",
    hillShort:"坡上快速且动作稳定",
    hillHard:"RPE 7–8，发力可控",
    hillSteady:"RPE 6–7，稳定输出",
    playHard:"RPE 7–8，收得住",
    playSteady:"RPE 6–7，节奏稳定",
  };
  const raceMeters = {tenK:10000, half:21097.5, marathon:42195};
  const goalKeys = {tenK:"10k", half:"half", marathon:"marathon"};
  const DIST_MILE = 1609.344;

  function equivalent(meters, benchmark) {
    return benchmark.seconds * (meters / benchmark.meters) ** 1.06;
  }

  function equivalentPace(seconds, benchmark) {
    const meters = benchmark.meters * (seconds / benchmark.seconds) ** (1/1.06);
    return seconds / meters * 1000;
  }

  function preset(from, thresholdFrom, raceGoal) {
    const enteredFiveK = from.fiveK ? {meters:5000, seconds:from.fiveK, source:"手填 5 公里成绩"} : null;
    const goalMark = raceGoal?.benchmark;
    const recent = enteredFiveK || (goalMark?.source === "manual" ?
      {meters:goalMark.meters, seconds:goalMark.seconds, source:"课表近期成绩"} : null);
    const threshold = from.threshold ?? thresholdFrom?.value ?? (recent ? equivalentPace(3600,recent) : null);
    const hour = threshold ? {meters:3600000 / threshold, seconds:3600, source:"由当前阈值配速估算"} : null;
    return {threshold, thresholdSource:from.threshold ? "手填阈值配速" : thresholdFrom?.source ||
      (recent ? recent.source : ""), benchmark:recent || hour, mile:from.mile, raceGoal};
  }

  function paceBand(basis, references) {
    if (basis === "threshold" && references.threshold) {
      return {pace:[references.threshold,references.threshold+5], source:references.thresholdSource};
    }
    if (basis === "mile" && references.mile) {
      const milePace = references.mile / DIST_MILE * 1000;
      return {pace:[milePace,milePace+8],source:"手填英里成绩"};
    }
    const benchmark = references.benchmark;
    if (!benchmark) return null;
    if (basis === "fiveK") {
      const pace = equivalent(5000,benchmark) / 5;
      return {pace:[pace,pace+8], source:benchmark.source};
    }
    if (basis === "aerobic") {
      const pace = equivalentPace(720,benchmark);
      return {pace:[pace,pace*1.025], source:benchmark.source};
    }
    if (basis === "mile") {
      const pace = equivalent(DIST_MILE,benchmark) / DIST_MILE * 1000;
      return {pace:[pace+5,pace+13], source:"英里等效配速估算"};
    }
    if (Object.hasOwn(raceMeters,basis)) {
      const distance = raceMeters[basis];
      const currentPace = equivalent(distance,benchmark) / distance * 1000;
      const goal = references.raceGoal;
      const trainingPace = goal?.distance === goalKeys[basis] && goal.goalPace ?
        Math.max(goal.goalPace,currentPace) : currentPace;
      return {pace:[trainingPace,trainingPace*1.035], source:benchmark.source};
    }
    return null;
  }

  function secondsFor(meters, pace) {
    return pace ? pace.map(p => Math.round(meters * p / 1000)) : null;
  }

  function mainDistance(session, pace) {
    if (session.meters) return session.meters;
    if (session.steps) return session.steps.reduce((total,value) => total+value,0);
    if (session.time && pace) return session.time[1] * 1000 / pace[0];
    return null;
  }

  function repetitions(session, group, pace, weeklyKm) {
    const base = session.sets;
    const cap = session.cap || group.cap;
    const distance = mainDistance(session,pace);
    if (weeklyKm == null || !cap || !distance) return {sets:base};
    const limit = Math.floor(weeklyKm*1000*cap/distance);
    if (limit < (session.steps ? 1 : 2)) {
      return {sets:null, note:"按近期周跑量，建议先选更短的工作段。"};
    }
    const last = Math.min(base[1],limit);
    return {sets:[Math.min(base[0],last),last]};
  }

  const fixedRest = {
    stride:["0:45–1:30","走或慢跑，呼吸平稳再开始。"],
    repeat200:["1:00–1:30","走或慢跑，充分恢复。"],
    repeat300:["1:30–2:00","走或慢跑，充分恢复。"],
    repeat400:["1:30–2:30","走或慢跑，充分恢复。"],
    shortAerobic:["0:45–1:30","轻松慢跑。"],
    tenK:["1:15–2:00","轻松慢跑。"],
    tenKLong:["2:00–3:00","轻松慢跑。"],
    half:["2:00–3:00","轻松慢跑。"],
    marathon:["600–1000 m","轻松慢跑。"],
    hillShort:["1:00–2:00","走回起点，以充分恢复为准。"],
    hillMedium:["1:30–2:30","走或慢跑下坡。"],
    hillLong:["2:00–3:00","走或慢跑下坡。"],
    f60:["1:00","轻松跑。"],
    f180:["2:00","轻松跑。"],
    3030:["0:30","轻松跑。"],
    distanceLadder:["见各段","按各段后标出的时长轻松跑。"],
    timeLadder:["1:00 / 3:00","段间轻松跑 1 分钟，整轮之间轻松跑 3 分钟。"],
  };
  const workRest = {
    threshold:{ratios:[.17,.22], min:45,max:180, fallback:"慢跑 1–2 分钟"},
    aerobic:{ratios:[.65,.9], min:60,max:240, fallback:"慢跑约为工作段的 2/3 至等长时间"},
  };

  function restSeconds(type, workTime) {
    const rule = workRest[type];
    return rule && workTime && workTime.map((work,index) =>
      Math.max(rule.min,Math.min(rule.max,Math.round(work*rule.ratios[index]/5)*5)));
  }

  function workout(group, session, references, weeklyKm) {
    const target = paceBand(session.basis,references);
    const pace = target?.pace;
    const time = session.time || secondsFor(session.meters,pace);
    const rep = repetitions(session,group,pace,weeklyKm);
    const rest = restSeconds(session.rest,time);
    const steps = session.steps?.map((meters,index) => ({
      meters, time:secondsFor(meters,pace),
      rest:index < session.steps.length-1 ? [60,90,120,90][index] : null,
    })) || session.timeSteps?.map((seconds,index) => ({
      time:[seconds,seconds],rest:index < session.timeSteps.length-1 ? 60 : null,
    }));
    const tooLong = session.basis === "aerobic" && session.meters && time?.[1] > 300;
    const fixed = fixedRest[session.rest];
    return {target,time,rep,rest,steps,effort:efforts[session.basis],
            recovery:fixed?.[0] || workRest[session.rest]?.fallback, recoveryMode:fixed?.[1],
            note:tooLong ? "若单组超过 5 分钟，可缩成 800 m 或改用计时组，保持目标强度。" : null};
  }

  return {groups, preset, workout, secondsFor, restSeconds};
})();
