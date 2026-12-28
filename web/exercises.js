// What Asha can guide, in words for the screen. `why` stays inside what each study found.
const pooled = { who: "Haasova et al., 2014", what: "19 trials pooled", url: "https://researchportal.plymouth.ac.uk/en/publications/the-acute-effects-of-physical-activity-on-cigarette-cravings-expl-2/" };
const bouts = { who: "Haasova et al., 2013", what: "review of short bouts of exercise", url: "https://pubmed.ncbi.nlm.nih.gov/22861822/" };
const press = { who: "Ussher, 2006", what: "60 smokers, randomised", url: "https://www.stir.ac.uk/research/hub/publication/498611" };
const tense = { who: "Ussher et al., 2009", what: "48 smokers, randomised", url: "https://www.stir.ac.uk/research/hub/publication/498779" };

export const GROUPS = [["move", ["chair_squats", "wall_pushups", "march", "brisk_walk"]], ["hold", ["palm_press", "leg_hold"]], ["calm", ["slow_breathing", "urge_surfing"]], ["mind", ["picture"]]];

export const EXERCISES = {
  en: {
    chair_squats: { name: "Chair squats", dose: "8 slow repetitions", tips: ["Weight in your heels", "Go only as low as feels easy"], why: "Short bouts of exercise eased cravings during the movement and for a while after it." },
    wall_pushups: { name: "Wall push-ups", dose: "8 slow repetitions", tips: ["Body in one straight line", "Step closer to make it easier"], why: "Short bouts of exercise eased cravings, and this one keeps your hands busy." },
    march: { name: "Brisk march", dose: "1 minute, on the spot", tips: ["Stand tall, land softly", "You should still be able to talk"], why: "Moderate and vigorous movement eased cravings the most." },
    brisk_walk: { name: "Brisk walk", dose: "90 seconds, away from the trigger", tips: ["Stay on a safe path", "Fast enough that singing is hard"], why: "Moderate and vigorous movement eased cravings the most. Walking also gets you away from what set it off." },
    palm_press: { name: "Palm press", dose: "5 holds of 7 seconds", tips: ["Elbows out, shoulders down", "Keep breathing while you press"], why: "Five minutes of tensing exercises like this lowered the wish to smoke straight away." },
    leg_hold: { name: "Seated leg hold", dose: "6 holds, changing legs", tips: ["Sit tall, toes towards you", "Lower it if your back complains"], why: "Tensing exercises lowered the wish to smoke. In everyday life the effect was short, about five minutes." },
    slow_breathing: { name: "Slow breathing", dose: "6 breaths, longer out than in", tips: ["Let your belly move", "Light-headed? Breathe normally"], why: "Simple breathing exercises lowered cravings while people practised them, though not a day later." },
    urge_surfing: { name: "Riding the wave", dose: "About 80 seconds, sitting still", tips: ["Nothing to get right", "Watch it, don’t fight it"], why: "Known as urge surfing. Students who learned it smoked less over the next week, though the urges still came." },
    picture: { name: "Picture a place", dose: "A short conversation", tips: ["Any place you love", "The smaller the detail, the better"], why: "A craving is partly a picture in the mind. Three minutes of a visual task made cravings weaker." },
  },
  hi: {
    chair_squats: { name: "Chair squats", dose: "8 बार, धीरे-धीरे", tips: ["वज़न एड़ियों पर", "उतना ही नीचे, जितना आराम से हो"], why: "थोड़ी देर की कसरत से craving कसरत के दौरान और उसके कुछ देर बाद तक कम हुई।" },
    wall_pushups: { name: "Wall push-ups", dose: "8 बार, धीरे-धीरे", tips: ["शरीर एक सीध में", "आसान करना हो तो दीवार के पास आएँ"], why: "थोड़ी देर की कसरत से craving कम हुई, और इसमें हाथ भी व्यस्त रहते हैं।" },
    march: { name: "Brisk march", dose: "1 मिनट, एक ही जगह", tips: ["सीधे खड़े रहें, पैर हल्के रखें", "इतना कि आप बात कर सकें"], why: "मध्यम और तेज़ कसरत से craving सबसे ज़्यादा कम हुई।" },
    brisk_walk: { name: "तेज़ चाल", dose: "90 सेकंड, उस जगह से दूर", tips: ["सुरक्षित रास्ते पर चलें", "इतना तेज़ कि गाना मुश्किल लगे"], why: "मध्यम और तेज़ कसरत से craving सबसे ज़्यादा कम हुई। चलने से आप उस जगह से दूर भी हो जाते हैं।" },
    palm_press: { name: "हथेली दबाना", dose: "7 सेकंड, 5 बार", tips: ["कोहनियाँ बाहर, कंधे नीचे", "दबाते हुए साँस लेते रहें"], why: "ऐसी कसरत के पाँच मिनट से सिगरेट की इच्छा तुरंत कम हुई।" },
    leg_hold: { name: "बैठकर पैर उठाना", dose: "6 बार, पैर बदलते हुए", tips: ["सीधे बैठें, पंजे अपनी ओर", "पीठ में खिंचाव हो तो पैर नीचे करें"], why: "ऐसी कसरत से सिगरेट की इच्छा कम हुई। रोज़मर्रा में असर छोटा रहा, क़रीब पाँच मिनट।" },
    slow_breathing: { name: "धीमी साँस", dose: "6 साँसें, छोड़ना ज़्यादा लंबा", tips: ["पेट को हिलने दें", "चक्कर लगे तो सामान्य साँस लें"], why: "साँस की आसान कसरत से उस समय craving कम हुई, हालाँकि अगले दिन तक असर नहीं रहा।" },
    urge_surfing: { name: "लहर के साथ", dose: "क़रीब 80 सेकंड, आराम से बैठकर", tips: ["इसमें सही-ग़लत कुछ नहीं", "लड़ना नहीं, बस देखना है"], why: "इसे urge surfing कहते हैं। जिन छात्रों ने इसे सीखा, उन्होंने अगले हफ़्ते कम सिगरेट पी, हालाँकि इच्छा तब भी उठी।" },
    picture: { name: "एक जगह की तस्वीर", dose: "छोटी सी बातचीत", tips: ["कोई भी प्यारी जगह", "जितनी बारीक बात, उतना अच्छा"], why: "Craving कुछ हद तक मन की एक तस्वीर है। तीन मिनट के देखने वाले काम से craving कमज़ोर हुई।" },
  },
};

export const SOURCES = {
  chair_squats: bouts, wall_pushups: bouts, march: pooled, brisk_walk: pooled, palm_press: press, leg_hold: tense,
  slow_breathing: { who: "Shahab et al., 2013", what: "96 smokers, randomised", url: "https://link.springer.com/doi/10.1007/s00213-012-2876-9" },
  urge_surfing: { who: "Bowen & Marlatt, 2009", what: "student smokers, randomised", url: "https://pubmed.ncbi.nlm.nih.gov/20025372/" },
  picture: { who: "Skorka-Brown et al., 2015", what: "31 people, one week", url: "https://researchportal.plymouth.ac.uk/en/publications/playing-tetris-decreases-drug-and-other-cravings-in-real-world-se-2/" },
};
