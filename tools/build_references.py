#!/usr/bin/env python3
"""Check the links of the Tax Code to its own anchors, and pin the wordings of its findings.

Every link of the text to an anchor of the same text is read: the article and
the part its words name, and the article and the part its anchor stands in.
The Tax Code numbers its provisions by points («пункт 14.1», «підпункт 14.1.1»),
so few references name a part; the dotted references are checked by pins.

The slice stands on the corpus and skeleton commits that contain the Tax Code;
they are later than the commits the other slices pin.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CORPUS = ROOT.parent / "source-of-truth"
DEFAULT_SKELETON = ROOT.parent / "skeleton"

CORPUS_COMMIT = "3a4cdbefcbc1e3e774b97609944ad969a5437f7a"
SKELETON_COMMIT = "6a8d64080211f1d5cc9b15017b5ce1e29b6138ab"
SOURCE_SHA256 = "37a59d1c719e3dbb171ceca99bd73172e13bda2dec6217d22c920f82a5cba81c"
NREG = "2755-17"
ACT_DIR = "2755-17"
SKELETON_SLUG = "2755-17"
SKELETON_LEAN = "tax"
EDITION_DATE = "2026-11-28"
EXPECTED_ARTICLES = 315

HEADING_RE = re.compile(r"^###### Стаття\s+(\d+(?:\s*-\s*\d+)*)\.?\s*(.*)$")
SECTION_RE = re.compile(r"^#{1,5}\s+\S")
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")

LIB = "TaxReferences"
TITLE_ON_NEXT_LINE = False
BODY_NOTES = frozenset()

# (line, name, wording on the softened line, the words it must capture, their values)
PINS = [
    (22085, "pensionRateRefersTo", r"визначеної у підпункті (164) (2) (19) пункту 164 2 статті 164 цього розділу", ("164", "2", "19"), (164, 2, 19)),
    (21125, "pensionPointExcluded", r"^підпункт (164) (2) (19) пункту 164 2 статті 164 (виключено)", ("164", "2", "19", "виключено"), (164, 2, 19)),
    (50863, "levyExemptionRefersTo", r"за ставками визначеними пунктом (167) (6) статті 167 цього кодексу$", ("167", "6"), (167, 6)),
    (22115, "ratePointExcluded", r"^пункт (167) (6) статті 167 (виключено)", ("167", "6", "виключено"), (167, 6)),
    (50704, "singleWindowRefersTo", r"відповідно до пункту (49) (17) статті 49 цього кодексу", ("49", "17"), (49, 17)),
    (10392, "singleWindowPointExcluded", r"^пункт (49) (17) статті 49 (виключено)", ("49", "17", "виключено"), (49, 17)),
    (28093, "agricultureRefersTo", r"визначеної у пункті (209) (19) статті 209 цього кодексу$", ("209", "19"), (209, 19)),
    (29320, "article209Heading", r"^стаття (209)$", ("209",), (209,)),
    (51346, "propertyRatesReferTo", r"визначені пунктом (266) (5) (1) пункту (265) (5) статті (265) цього кодексу", ("266", "5", "1", "265", "5", "265"), (266, 5, 1, 265, 5)),
    (44076, "invoiceExplanationsReferTo", r"відповідно до підпункту (201) (16) (2) пункту 201 16 статті 201 цього кодексу$", ("201", "16", "2"), (201, 16, 2)),
    (45162, "debtRuleRefersTo", r"^5 норми пункту (159) (1) статті 159 цього кодексу не поширюються", ("159", "1"), (159, 1)),
    (45213, "depreciationGroupsReferTo", r"відповідно до пункту (145) (1) статті 145 цього кодексу", ("145", "1"), (145, 1)),
    (37266, "coefficientsReferTo", r"а також коригуючих коефіцієнтів згідно з пунктом (252) (2) статті 252", ("252", "2"), (252, 2)),
    (35017, "point252_2IsAbout", r"^(252) (2) платники рентної плати .* здійснюють для цілей оподаткування (окремий)", ("252", "2", "окремий"), (252, 2)),
    (35577, "coefficientsStandIn", r"^(252) (22) до ставок рентної плати .* застосовуються (коригуючі коефіцієнти)", ("252", "22", "коригуючі коефіцієнти"), (252, 22)),
    (35476, "gasShallowRow", r"^з покладів які (повністю або частково) залягають на глибині до (5000) метрів$", ("повністю або частково", "5000"), (5000,)),
    (35485, "gasDeepRow", r"^з покладів які (повністю або частково) залягають на глибині понад (5000) метрів$", ("повністю або частково", "5000"), (5000,)),
    (35460, "oilDeepRow", r"^з покладів які (повністю) залягають на глибині понад (5000) метрів$", ("повністю", "5000"), (5000,)),
    (37785, "carTaxFromMonthOf", r"починаючи з місяця в якому (виникло право власності) на такий об.?єкт", ("виникло право власності",), (26762,)),
    (37824, "carTaxAlsoFromMonthOf", r"починаючи з місяця в якому (проведено реєстрацію)", ("проведено реєстрацію",), (26766,)),
    (33331, "conditionalCodeRefersTo", r"умовний код визначений підпунктом (230) (1) (3) пункту 230 1 (цієї статті)$", ("230", "1", "3", "цієї статті"), (231,)),
    (35512, "shelfRowRegardless", r"у межах континентального шельфу .* (незалежно від глибини залягання покладів та дати поч)", ("незалежно від глибини залягання покладів та дати поч",), (1,)),
    (35514, "shelfRate", r"^(11) 00$", ("11",), (11,)),
    (35516, "jointActivityRowRegardless", r"^природний газ видобутий під час виконання договорів про спільну діяльність (незалежно від глибини залягання покладів та дати початку буріння свердловини)$", ("незалежно від глибини залягання покладів та дати початку буріння свердловини",), (1,)),
    (35518, "jointActivityRate", r"^(70) 00$", ("70",), (70,)),
    (32524, "strayFragment", r"^(а також скраплений газ та бутан ізобутан)$", ("а також скраплений газ та бутан ізобутан",), (229, 3, 18)),
    (32113, "confiscatedSoldExcept", r"^228 5 вилучені в дохід держави конфісковані підакцизні товари (крім спирту етилового алкогольних напоїв і тютюнових виробів) у разі їх реалізації", ("крім спирту етилового алкогольних напоїв і тютюнових виробів",), (228, 5)),
    (32125, "confiscatedDestroyed", r"^228 7 вилучені в дохід держави конфісковані тютюнові вироби та (рідини що використовуються в електронних сигаретах) підлягають знищенню", ("рідини що використовуються в електронних сигаретах",), (228, 7)),
    (39837, "rateChangeDaysA", r"заяви щодо зміни ставки єдиного податку не пізніше ніж за (10) календарних днів до початку", ("10",), (10,)),
    (40800, "rateChangeDaysB", r"^у разі зміни ставки єдиного податку заява подається платником єдиного податку третьої групи не пізніше ніж за (15) календарних днів", ("15",), (15,)),
    (39960, "newPayerWindowDays", r"які протягом (10) календарних днів з дня державної реєстрації подали", ("10",), (10,)),
    (40899, "newPayerWindowMonth", r"^298 8 5 зареєстровані в установленому порядку фізичні особи підприємці які (до закінчення місяця) в якому відбулася державна реєстрація подали", ("до закінчення місяця",), (298, 8, 5)),
    (44286, "point71First", r"^(71) тимчасово на період що закінчується останнім календарним днем місяця", ("71",), (71,)),
    (44298, "point71Second", r"^(71) тимчасово до 31 грудня 2020 року", ("71",), (71,)),
    (44310, "point72First", r"^(72) тимчасово на період", ("72",), (72,)),
    (44319, "point72Second", r"^(72) установити що у період з 1 січня 2016 року", ("72",), (72,)),
    (44352, "point74First", r"^(74) тимчасово до 31 грудня 2020 року", ("74",), (74,)),
    (44361, "point74Second", r"^(74) тимчасово до 1 січня 2023 року", ("74",), (74,)),
    (52508, "point62First", r"^(62) тимчасово до 31 грудня 2020 року", ("62",), (62,)),
    (52514, "point62Second", r"^(62) установити що для цілей застосування", ("62",), (62,)),
    (42672, "japaneseTermAppliesIn", r"застосовується у пункті (46) підрозділу 2 пункті (38) підрозділу 4 та пункті 16 1 підрозділу 10", ("46", "38"), (46, 38)),
    (43941, "japaneseProjectPoint", r"^(47) тимчасово на період реалізації проекту модернізації бортницької станції", ("47",), (47,)),
    (42819, "charityRefersTo", r"підпункту в підпункту (170) (7) (2) пункту (170) (2) статті 170", ("170", "7", "2", "170", "2"), (170, 7, 2, 170, 2)),
    (39204, "definedBySectionThree", r"(сюрвейєрами аварійними комісарами та аджасте)", ("сюрвейєрами аварійними комісарами та аджасте",), (3,)),
    (40902, "waysOfFilingRefersTo", r"в один із способів визначених частинами (1) (4) підпункту 298 1 1", ("1", "4"), (1, 2, 3, 4)),
    (51067, "mobilisedReliefNotBefore", r"але не раніше 24 лютого (2022) року", ("2022",), (2022,)),
    (51085, "mobilisedReliefAppliesFrom", r"^положення цього пункту застосовуються з першого дня мобілізації оголошеної указом президента україни від 17 березня (2014) року", ("2014",), (2014,)),
    (51733, "penaltyRefersTo", r"^44 штрафні санкції передбачені абзацом другим пункту (126) (1) статті 126 цього кодексу не застосовуються до (узгоджених сум грошових зобов.?язань)", ("126", "1", "узгоджених сум грошових зобов'язань"), (126, 1)),
    (17658, "point126_1IsAbout", r"^(126) (1) (неподання або подання податкової інформації банками)", ("126", "1", "неподання або подання податкової інформації банками"), (126, 1)),
    (53702, "safeConditionsReferTo", r"безпечних умов для проведення перевірок які визначені підпунктом (69) (2 1) цього пункту", ("69", "2 1"), (69, 201)),
    (52904, "safeConditionsStandIn", r"^(69) (2 2) документальні та фактичні перевірки під час дії воєнного стану проводяться за наявності (безпечних умов)", ("69", "2 2", "безпечних умов"), (69, 202)),
    (51082, "demobilisedReportDays", r"протягом (150) календарних днів з дня її демобілізації", ("150",), (150,)),
    (51097, "demobilisedDutiesDays", r"за умови виконання таких обов.?язків протягом (180) календарних днів з дня демобілізації", ("180",), (180,)),
    (52592, "townListedOnce", r"^м (привілля) луганської області$", ("привілля",), (68,)),
    (52610, "townListedTwice", r"^м (привілля) луганської області$", ("привілля",), (68,)),
    (29029, "vatServicesReferTo", r"за ставкою 7 відсотків для послуг визначених абзацами (четвертим) (шостим)", ("четвертим", "шостим"), (4, 5, 6)),
    (26161, "paragraphFourIs", r"^(ввезення на митну територію україни незареєстрованих лікарських засобів)", ("ввезення на митну територію україни незареєстрованих лікарських засобів",), (4,)),
    (26185, "hotelsParagraph", r"^(постачання послуг із тимчасового розміщування проживання що надаються готелями)", ("постачання послуг із тимчасового розміщування проживання що надаються готелями",), (8,)),
    (27535, "postalOperatorRefersTo", r"сплаченого нарахованого відповідно до підпункту (191) (1) (2) пункту 191 1 статті 191", ("191", "1", "2"), (191, 1, 2)),
    (25969, "point191_1_2IsAbout", r"^(191) (1) (2) (датою виникнення податкових зобов.?язань)", ("191", "1", "2", "датою виникнення податкових зобов'язань"), (191, 1, 2)),
    (25972, "postalPaymentStandsIn", r"^(191) (1) (3) (сплата податку) нарахованого у реєстрах", ("191", "1", "3", "сплата податку"), (191, 1, 3)),
    (24038, "inheritanceRefersTo", r"зазначеним у підпункті (174) (2) (2) (цього пунк)", ("174", "2", "2", "цього пунк"), (174, 4)),
    (24949, "unclaimedPropertyCustomsA", r"майна визначеного у статті (243) митного кодексу", ("243",), (243,)),
    (26515, "unclaimedPropertyCustomsB", r"майна визначеного у статті (184) митного кодексу", ("184",), (184,)),
    (8238, "cfcShareInDefinition", r"^б володіє часткою в іноземній юридичній особі у розмірі більше ніж (10) відсотків", ("10",), (10,)),
    (8403, "cfcShareInTaxRule", r"володіє часткою або контролює частку в розмірі (25) і більше відсотків", ("25",), (25,)),
    (10443, "netProfitTermRefersTo", r"у строки передбачені пунктом (49) (18) (2) статті 49", ("49", "18", "2"), (49, 18, 2)),
    (10419, "annualNetProfitDays", r"яка розраховується наростаючим підсумком за рік протягом (60) календарних", ("60",), (60,)),
    (10401, "quarterDays", r"^49 18 2 календарному кварталу або календарному півріччю .* протяг\w* (40) календарних", ("40",), (40,)),
    (11355, "article86PlacedIn", r"пункту (86) 7 статті 86 розділу (i) цього кодексу", ("86", "i"), (86, 1)),
    (5922, "dutyEndsOn", r"^37 3 2 смерть фізичної особи (визнання її недієздатною або безвісно відсутньою)$", ("визнання її недієздатною або безвісно відсутньою",), (37, 3, 2)),
    (15531, "dutyPerformedByGuardian", r"яка (визнана судом недієздатною) здійс", ("визнана судом недієздатною",), (99, 3)),
    (447, "stabilityMonths", r"не можуть вноситися пізніш як за (шість) місяців до початку нового бюд", ("шість",), (6,)),
    (696, "localDecisionsUntilJuly", r"до (15) (липня) року що переду", ("15", "липня"), (15, 7)),
    (4782, "debtFunctionNames", r"перед державою автономною республікою крим (обласною радою) чи м", ("обласною радою",), (1901138,)),
    (4011, "familyDefinedFor", r"^14 1 263 членами сім.?ї фізичної особи першого ступеня споріднення для цілей розділу (iv) цього кодексу", ("iv",), (4,)),
    (37944, "familyUsedInTouristLevy", r"^ж члени сім.?ї фізичної особи першого та або другого ступеня споріднення визначені відповідно до підпункту (14) (1) (263)", ("14", "1", "263"), (12,)),
    (2916, "repoNumberExcluded", r"^(14) (1) (167) виключено$", ("14", "1", "167"), (14, 1, 167)),
    (2919, "repoNumberLive", r"^(14) (1) (167) операція репо", ("14", "1", "167"), (14, 1, 167)),
    (2958, "consultationNumberExcluded", r"^(14) (1) (173) виключено$", ("14", "1", "173"), (14, 1, 173)),
    (2961, "consultationNumberLive", r"^(14) (1) (173) узагальнююча податкова консультація", ("14", "1", "173"), (14, 1, 173)),
    (47259, "stampCapUntil2029", r"не може перевищувати (115) відсотків", ("115",), (115,)),
    (47271, "stampCapMartialLaw", r"не може перевищувати (120) відсотків", ("120",), (120,)),
    (47677, "refineryLiabilityFromA", r"застосовуються з 1 (січня) 2020 року$", ("січня",), (1,)),
    (45084, "refersToPoint15", r"особливості оподаткування передбачені пунктом (15) підрозді", ("15",), (15,)),
    (50734, "point15Excluded", r"^пункт (15) підрозділу 10 розділу хх (виключено)", ("15", "виключено"), (15,)),
    (45426, "refersToArticles", r"^23 норми статей 135 (159) 192 та пункту 5 підрозділу 4 розділу xx податкового кодексу україни не поширюються", ("159",), (159,)),
    (48446, "aviationPetrol2027", r"^(41) (69)$", ("41", "69"), (4169,)),
    (48547, "jetFuel2027", r"^(41) (09)$", ("41", "09"), (4109,)),
    (21680, "familyDefinedFirst", r"^(для цілей цього підпункту до членів сімей учасників бойових дій) працівників підприємств", ("для цілей цього підпункту до членів сімей учасників бойових дій",), (165, 1, 54)),
    (21716, "familyDefinedSecond", r"^(для цілей цього підпункту до членів сімей учасників бойових дій) та або учасників масових акцій", ("для цілей цього підпункту до членів сімей учасників бойових дій",), (165, 1, 54)),
    (23405, "cfcProfitRefersTo", r"визначеному підпунктом (141) (4) (2) пункту (141) (2) статті", ("141", "4", "2", "141", "2"), (141, 4, 2, 141, 2)),
    (22838, "charityListRefersTo", r"підпункту б підпункту (170) (7) (8) пункту (170) (8) статт", ("170", "7", "8", "170", "8"), (170, 7, 8, 170, 8)),
    (21098, "instalmentMonths", r"до 20 числа місяця наступного за кожним календарним кварталом до 20 (квітня) до 20 (липня) до", ("квітня", "липня"), (4, 7)),
    (22205, "treasuryParagraphOnce", r"^(органи що здійснюють казначейське обслуговування бюджетних коштів в установленому бюджетним кодексом україни порядку)", ("органи що здійснюють казначейське обслуговування бюджетних коштів в установленому бюджетним кодексом україни порядку",), (168, 4, 4)),
    (22208, "treasuryParagraphTwice", r"^(органи що здійснюють казначейське обслуговування бюджетних коштів в установленому бюджетним кодексом україни порядку)", ("органи що здійснюють казначейське обслуговування бюджетних коштів в установленому бюджетним кодексом україни порядку",), (168, 4, 4)),
    (50458, "offenceListFirst", r"164 1 164 2 щодо (фізичної особи підпри)", ("фізичної особи підпри",), (1640200, 1)),
    (50494, "offenceListSecond", r"164 1 164 2 щодо (самозайнятої особи) 165 1", ("самозайнятої особи",), (1640200, 2)),
    (16989, "selfFineRefersToParagraphs", r"^120 2 невиконання платником податків вимог передбачених абзацами (третім) (п.?ятим) пункту 50 1 статті 50", ("третім", "п'ятим"), (3, 4, 5)),
    (10509, "fivePercentOption", r"^(б) або відобразити суму недоплати у складі декларації", ("б",), (6,)),
    (16275, "guiltWhereProvided", r"протиправне (винне у випадках прямо передбачених цим кодексом) діяння", ("винне у випадках прямо передбачених цим кодексом",), (109, 1)),
    (16383, "guiltUnlessExcepted", r"за умови наявності в її діянні дії або бездіяльності (вини крім випа)", ("вини крім випа",), (112, 1)),
    (16836, "platformNoReportFine", r"^тягне за собою накладення штрафу у (100) розмірів мінімальної заробітної плати", ("100",), (100,)),
    (16743, "accountsLateReportCap", r"за кожний календарний день несвоєчасного подання звіту про підзвітні рахунки (але не більше 10)", ("але не більше 10",), (100,)),
    (16893, "agentReportFineA", r"^тягнуть за собою накладення штрафу в розмірі (1020) гривень$", ("1020",), (1020,)),
    (16974, "agentReportFineB", r"^тягнуть за собою накладення штрафу в розмірі (340) гривень за кожне таке неподання або несвоєчасне подання$", ("340",), (340,)),
    (16167, "mutualProcedureDaysA", r"в адміністративному порядку протягом (10) робочих дні", ("10",), (10,)),
    (16176, "mutualProcedureDaysB", r"не пізніше (1095) календарних дн", ("1095",), (1095,)),
    (13968, "lateDocumentsWorkingDays", r"надає документи менше ніж за (три робочі дні) до дня її завершення", ("три робочі дні",), (3, 1)),
    (9774, "lateDocumentsDays", r"надає документи менше ніж за (три дні) до дня її завершення", ("три дні",), (3, 0)),
]

GUARDS = [
    ("noSuchArticles", r"^стаття (?:145|153|159)(?: |$)", []),
    ("article209HasNoTitle", r"^стаття 209$", [29320]),
]

EXPECTED_COUNTS = {'reference': 2800, 'selfReference': 3, 'pin': 110}
EXPECTED_TALLIES = {'byKind': {'article': 534, 'bareArticle': 81, 'other': 410, 'part': 1752, 'point': 23},
 'notInForce': [[46362, 2440000], [46365, 2440000], [46371, 2440000]],
 'anchorMissing': [],
 'anchorElsewhere': [],
 'partElsewhere': [],
 'selfChecked': 3,
 'selfMissing': [],
 'duplicatePoints': [[19379, '2']]}

EXTRA_LEAN = [
    "/-- Three provisions in force refer to points whose exclusion the text itself records. -/",
    "theorem references_to_excluded_points :",
    "    pensionRateRefersTo = pensionPointExcluded ∧ levyExemptionRefersTo = ratePointExcluded ∧",
    "      singleWindowRefersTo = singleWindowPointExcluded := by",
    "  decide",
    "",
    "/-- The reference of the electronic administration article names article 209, whose heading has no text. -/",
    "theorem reference_to_the_article_without_text :",
    "    article209Heading.all (fun a => agricultureRefersTo.take 1 = [a]) = true := by",
    "  decide",
    "",
    "/-- One reference names a point of article 266 as a point of article 265. -/",
    "theorem point_of_one_article_inside_another : propertyRatesReferTo = [266, 5, 1, 265, 5] := by",
    "  decide",
    "",
    "/-- Dotted references whose targets have no line in the text. -/",
    "theorem dotted_references_without_targets :",
    "    invoiceExplanationsReferTo = [201, 16, 2] ∧ debtRuleRefersTo = [159, 1] ∧ depreciationGroupsReferTo = [145, 1] := by",
    "  decide",
    "",
    "/-- The reference for correcting coefficients names point 252.2; they stand in point 252.22. -/",
    "theorem coefficients_are_in_another_point :",
    "    coefficientsReferTo = point252_2IsAbout ∧ coefficientsReferTo ≠ coefficientsStandIn := by",
    "  decide",
    "",
    "/-- Both gas rows say «повністю або частково» at the same depth, so a deposit lying on both",
    "sides of it stands in both. -/",
    "theorem gas_rows_share_the_depth : gasShallowRow = gasDeepRow ∧ gasDeepRow = oilDeepRow := by",
    "  decide",
    "",
    "/-- Two rows apply regardless of depth, with different rates. -/",
    "theorem two_rates_regardless_of_depth :",
    "    shelfRowRegardless = jointActivityRowRegardless ∧ (shelfRate.zip jointActivityRate).all (fun p => decide (p.1 < p.2)) = true := by",
    "  decide",
    "",
    "/-- Wordings from articles 216–286. -/",
    "theorem excise_and_rent_wordings :",
    "    carTaxFromMonthOf ≠ carTaxAlsoFromMonthOf ∧ conditionalCodeRefersTo = [231] ∧ strayFragment = [229, 3, 18] ∧",
    "      confiscatedSoldExcept = [228, 5] ∧ confiscatedDestroyed = [228, 7] := by",
    "  decide",
    "",
    "/-- The same application of a third-group payer has two deadlines. -/",
    "theorem two_deadlines_for_the_rate_change :",
    "    (rateChangeDaysA.zip rateChangeDaysB).all (fun p => decide (p.1 < p.2)) = true := by",
    "  decide",
    "",
    "/-- Four numbers of points are used twice in the transitional provisions. -/",
    "theorem point_numbers_used_twice :",
    "    point71First = point71Second ∧ point72First = point72Second ∧ point74First = point74Second ∧ point62First = point62Second := by",
    "  decide",
    "",
    "/-- The definition names point 46 of subsection 2; the project stands in point 47. -/",
    "theorem definition_names_the_neighbouring_point :",
    "    japaneseProjectPoint.all (fun p => !japaneseTermAppliesIn.contains p) = true := by",
    "  decide",
    "",
    "/-- The relief for mobilised persons has two starting years in one point. -/",
    "theorem relief_has_two_starting_years :",
    "    (mobilisedReliefAppliesFrom.zip mobilisedReliefNotBefore).all (fun p => decide (p.1 < p.2)) = true := by",
    "  decide",
    "",
    "/-- References whose target is about something else. -/",
    "theorem references_to_points_about_something_else :",
    "    penaltyRefersTo = point126_1IsAbout ∧ safeConditionsReferTo ≠ safeConditionsStandIn ∧",
    "      postalOperatorRefersTo = point191_1_2IsAbout ∧ postalOperatorRefersTo ≠ postalPaymentStandsIn ∧",
    "      paragraphFourIs.all (vatServicesReferTo.contains ·) = true ∧ hotelsParagraph.all (fun p => !vatServicesReferTo.contains p) = true := by",
    "  decide",
    "",
    "/-- The report is due in 150 days, the other duties in 180. -/",
    "theorem report_is_due_earlier :",
    "    (demobilisedReportDays.zip demobilisedDutiesDays).all (fun p => decide (p.1 < p.2)) = true := by",
    "  decide",
    "",
    "/-- Other wordings of the linear read. -/",
    "theorem linear_read_wordings :",
    "    newPayerWindowDays = [10] ∧ newPayerWindowMonth = [298, 8, 5] ∧ charityRefersTo = [170, 7, 2, 170, 2] ∧ definedBySectionThree = [3] ∧",
    "      waysOfFilingRefersTo.length = 4 ∧ townListedOnce = townListedTwice ∧ inheritanceRefersTo = [174, 4] ∧",
    "      unclaimedPropertyCustomsA ≠ unclaimedPropertyCustomsB := by",
    "  decide",
    "",
    "/-- A co-owner controls a foreign company above 10 percent; the taxation rule still speaks of 25. -/",
    "theorem two_thresholds_for_a_controlled_company :",
    "    (cfcShareInDefinition.zip cfcShareInTaxRule).all (fun p => decide (p.1 < p.2)) = true := by",
    "  decide",
    "",
    "/-- The annual calculation is sent to the term of point 49.18.2 (40 days) and has its own term of 60. -/",
    "theorem two_terms_for_the_annual_calculation :",
    "    netProfitTermRefersTo = [49, 18, 2] ∧ (quarterDays.zip annualNetProfitDays).all (fun p => decide (p.1 < p.2)) = true := by",
    "  decide",
    "",
    "/-- Two numbers of article 14 stand twice in the text: once as excluded and once with content. -/",
    "theorem numbers_both_excluded_and_live :",
    "    repoNumberExcluded = repoNumberLive ∧ consultationNumberExcluded = consultationNumberLive := by",
    "  decide",
    "",
    "/-- Two caps on excise stamps run at the same time. -/",
    "theorem two_caps_on_excise_stamps :",
    "    (stampCapUntil2029.zip stampCapMartialLaw).all (fun p => decide (p.1 < p.2)) = true := by",
    "  decide",
    "",
    "/-- One row of two otherwise equal rows differs in the last period. -/",
    "theorem one_rate_breaks_the_pair : jetFuel2027 ≠ aviationPetrol2027 := by",
    "  decide",
    "",
    "/-- The reference names paragraphs three to five; the five percent option is the sixth. -/",
    "theorem five_percent_option_is_outside :",
    "    fivePercentOption.all (fun p => !selfFineRefersToParagraphs.contains p) = true := by",
    "  decide",
    "",
    "/-- The same failure of a tax agent to report has two fines. -/",
    "theorem two_fines_for_one_report :",
    "    (agentReportFineB.zip agentReportFineA).all (fun p => decide (p.1 < p.2)) = true := by",
    "  decide",
    "",
    "/-- Wordings of the linear read, first half of the Code and transitional provisions. -/",
    "theorem more_linear_read_wordings :",
    "    article86PlacedIn = [86, 1] ∧ dutyEndsOn = [37, 3, 2] ∧ dutyPerformedByGuardian = [99, 3] ∧ stabilityMonths = [6] ∧",
    "      localDecisionsUntilJuly = [15, 7] ∧ familyDefinedFor = [4] ∧ familyUsedInTouristLevy = [12] ∧ refersToPoint15 = point15Excluded ∧",
    "      refersToArticles = [159] ∧ familyDefinedFirst = familyDefinedSecond ∧ cfcProfitRefersTo = [141, 4, 2, 141, 2] ∧",
    "      charityListRefersTo = [170, 7, 8, 170, 8] ∧ instalmentMonths = [4, 7] ∧ treasuryParagraphOnce = treasuryParagraphTwice ∧",
    "      offenceListFirst ≠ offenceListSecond ∧ guiltWhereProvided = [109, 1] ∧ guiltUnlessExcepted = [112, 1] ∧",
    "      platformNoReportFine = accountsLateReportCap ∧ mutualProcedureDaysA = [10] ∧ mutualProcedureDaysB = [1095] ∧",
    "      lateDocumentsWorkingDays ≠ lateDocumentsDays ∧ refineryLiabilityFromA = [1] ∧ debtFunctionNames = [1901138] := by",
    "  decide",
    "",
]


ANCHOR_RE = re.compile(r'^<a id="n(\d+)"></a>\s*$')
INNER_RE = re.compile(r"\[([^\]]*)\]\(#n(\d+)\)")
STRUCK_NOTE_RE = re.compile(r"^> \{Стат(?:тю|ті|тя) (\d+(?:\s*-\s*\d+)*) (?:виключено|втратила чинність)")
STRUCK_TITLE_RE = re.compile(r"виключено|втратил[аи] чинність")
ARTICLE_IN_TEXT_RE = re.compile(r"стат\S+ (\d+(?:-\d+)*)")
BARE_RE = re.compile(r"^\d+(?:-\d+)*$")
PART_WORD_RE = re.compile(r"^(?:частин|пункт|підпункт|абзац|реченн)")
PART_NAMED_RE = re.compile(r"частин\S* ([а-яіїєґ']+)")
PART_AT_RE = re.compile(r"^(\d+)\\?\. ")
POINT_LABEL_RE = re.compile(r"^(\d+(?:-\d+)?)\\?\) ")
POINT_AT_RE = re.compile(r"^(?:\d+(?:-\d+)?\\?\)|[а-яіїєґ](?:-\d+)?\\?\)|\\?- |\*\*примітк|примітк)", re.I)
ORDINALS = {
    "перш": 1, "друг": 2, "трет": 3, "четверт": 4, "п'ят": 5, "шост": 6, "сьом": 7, "восьм": 8,
    "дев'ят": 9, "десят": 10, "одинадцят": 11, "дванадцят": 12, "тринадцят": 13, "чотирнадцят": 14,
    "п'ятнадцят": 15, "шістнадцят": 16, "сімнадцят": 17, "вісімнадцят": 18, "дев'ятнадцят": 19, "двадцят": 20,
}


def ordinal_of(word: str) -> int | None:
    for stem in sorted(ORDINALS, key=len, reverse=True):
        if word.startswith(stem) and len(word) - len(stem) <= 3:
            return ORDINALS[stem]
    return None


def lowered(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("ʼ", "'").replace("`", "'").replace("\\", "")
    return re.sub(r"\s+", " ", text).strip().lower()


def split_token(token: str, known: set) -> tuple | None:
    """«41-1» is an article, «39-41» is a run of articles: the headings decide. None: neither."""
    whole = tuple(int(piece) for piece in token.split("-"))
    if whole in known:
        return whole, whole
    runs = [(whole[:cut], whole[cut:]) for cut in range(1, len(whole))]
    runs = [(a, b) for a, b in runs if a in known and b in known and a < b]
    if len(runs) == 1:
        return runs[0]
    return None


def walk_references(lines: list[str], title_on_next_line: bool, body_notes: frozenset = frozenset()) -> dict:
    """Every link of the text to an anchor of the same text: the article and the part its words
    name, and the article and the part its anchor stands in.

    A part is the number a paragraph starts with («2. …»). In an article that numbers no
    paragraph, it is the count of paragraphs, without the points of a list and without notes."""
    headings: list[dict] = []
    anchors: dict[int, dict] = {}
    links: list[dict] = []
    struck_notes: set = set()
    article: dict | None = None
    seen: dict = defaultdict(int)
    pending: list[int] = []
    skip_title = False
    struck_block = False
    self_refs: list[dict] = []
    duplicates: list[dict] = []
    for line_no, line in enumerate(lines, 1):
        opening = "/\\*" in line
        closing = "\\*/" in line
        inside = struck_block or opening
        struck_block = inside and not closing
        anchor = ANCHOR_RE.match(line)
        if anchor:
            pending.append(int(anchor.group(1)))
            continue
        if not line.strip():
            continue
        heading = HEADING_RE.match(line)
        note = line.lstrip().startswith(">") and line_no not in body_notes
        text = line.lstrip("> ") if line_no in body_notes else line
        if heading:
            key = parse_key(heading.group(1))
            seen[key] += 1
            title = heading.group(2).strip()
            article = {
                "key": key, "code": code_of(key), "line": line_no, "headingOrdinal": seen[key],
                "excluded": bool(STRUCK_TITLE_RE.search(title.lower())),
                "numbered": False, "paragraphs": 0, "part": 0, "anchors": [],
                "points": defaultdict(set), "pending": [], "list": set(),
            }
            headings.append(article)
            skip_title = title_on_next_line and not title
            if title and not title_on_next_line:
                article["paragraphs"] = 1
                article["part"] = 1
        elif SECTION_RE.match(line):
            article = None
        struck = STRUCK_NOTE_RE.match(line)
        if struck:
            struck_notes.add(parse_key(struck.group(1)))
        if article is not None and not heading and not note and not inside:
            if skip_title:
                skip_title = False
            else:
                numbered = PART_AT_RE.match(text)
                if numbered:
                    article["numbered"] = True
                    article["part"] = int(numbered.group(1))
                elif not POINT_AT_RE.match(lowered(text)):
                    article["paragraphs"] += 1
                    if not article["numbered"]:
                        article["part"] = article["paragraphs"]
                label = POINT_LABEL_RE.match(text)
                if label and label.group(1) == "1":
                    article["list"] = set()
                if label:
                    if label.group(1) in article["list"]:
                        duplicates.append({"line": line_no, "article": article["code"], "part": article["part"], "point": label.group(1)})
                    article["points"][article["part"]].add(label.group(1))
                    article["list"].add(label.group(1))
                article["pending"].append((line_no, article["part"], lowered(INNER_RE.sub(r"\1", text))))
        for number in pending:
            if number in anchors:
                raise ParseError(f"line {line_no}: anchor n{number} twice")
            anchors[number] = {
                "line": line_no,
                "code": article["code"] if article else 0,
                "kind": "heading" if heading else "note" if note else "body",
                "struck": code_of(parse_key(struck.group(1))) if struck else 0,
                "part": article["part"] if article and not note else 0,
                "article": article,
            }
        pending = []
        if note or heading or inside:
            continue
        for found in INNER_RE.finditer(line):
            links.append({"line": line_no, "from": article["code"] if article else 0, "text": found.group(1), "anchor": int(found.group(2))})
    in_force = {h["key"] for h in headings if not h["excluded"]}
    known = {h["key"] for h in headings}
    references = [reference_of(link, anchors, known, in_force, struck_notes) for link in links]
    by_key = {h["key"]: h for h in headings if not h["excluded"]}
    for h in headings:
        for line_no, part, text in h["pending"]:
            if h["numbered"]:
                self_refs.extend(self_references(h, line_no, part, text))
            self_refs.extend(cross_references(h, line_no, text, by_key))
    for h in headings:
        h["parts"] = sorted(k for k in h["points"] if k) if h["numbered"] else []
        del h["anchors"], h["part"], h["points"], h["pending"], h["list"]
    return {
        "headings": headings, "struckNotes": sorted(code_of(k) for k in struck_notes),
        "references": references, "selfReferences": self_refs, "duplicatePoints": duplicates,
    }


ORD = "(?:" + "|".join(sorted(ORDINALS, key=len, reverse=True)) + r")[а-яіїєґ']{0,3}"
SELF_PARTS_RE = re.compile(r"частин[а-яіїє]* ((?:" + ORD + r"(?:, | і | та | або | - )?)+) цієї статті")
SELF_POINTS_RE = re.compile(r"пункт[а-яіїє]* ((?:\d+(?:-\d+)?(?:, | і | та | або | - )?)+) (?:частини (" + ORD + r") цієї статті|цієї частини)")


def self_references(article: dict, line_no: int, part: int, text: str) -> list[dict]:
    """«частиною другою цієї статті», «пунктом 2 частини першої цієї статті», «пунктами 1, 4 цієї
    частини»: does the article have that part, does the part have that point."""
    found: list[dict] = []
    parts = {k for k in article["points"] if k} | {p for _, p, _ in article["pending"] if p}
    for match in SELF_PARTS_RE.finditer(text):
        for word in re.split(r", | і | та | або | - ", match.group(1).strip()):
            number = ordinal_of(word)
            found.append({"line": line_no, "article": article["code"], "kind": "part", "part": number or 0,
                          "point": "", "exists": bool(number) and number in parts})
    for match in SELF_POINTS_RE.finditer(text):
        target = ordinal_of(match.group(2)) if match.group(2) else part
        labels = article["points"].get(target or 0, set())
        for piece in re.split(r", | і | та | або ", match.group(1).strip()):
            for label in resolve_labels(piece.strip(), labels):
                found.append({"line": line_no, "article": article["code"], "kind": "point", "part": target or 0,
                              "point": label, "exists": label in labels})
    return found


CROSS_PARTS_RE = re.compile(r"частин[а-яіїє]* ((?:" + ORD + r"(?:, | і | та | або | - )?)+) статті (\d+(?:-\d+)*) цього кодексу")
CROSS_POINTS_RE = re.compile(r"пункт[а-яіїє]* ((?:\d+(?:-\d+)?(?:, | і | та | або | - )?)+) частини (" + ORD + r") статті (\d+(?:-\d+)*) цього кодексу")


def cross_references(article: dict, line_no: int, text: str, by_key: dict) -> list[dict]:
    """«частиною третьою статті 545 цього Кодексу», «пунктом 5 частини шостої статті 100 цього
    Кодексу»: does the article named have that part, does the part have that point. Only for
    an article in force that numbers its parts."""
    found: list[dict] = []
    for match in CROSS_PARTS_RE.finditer(text):
        target = by_key.get(tuple(int(piece) for piece in match.group(2).split("-")))
        if not target or not target["numbered"]:
            continue
        parts = {k for k in target["points"] if k} | {p for _, p, _ in target["pending"] if p}
        for word in re.split(r", | і | та | або | - ", match.group(1).strip()):
            number = ordinal_of(word)
            found.append({"line": line_no, "article": article["code"], "kind": "crossPart", "part": number or 0,
                          "point": "", "exists": bool(number) and number in parts})
    for match in CROSS_POINTS_RE.finditer(text):
        target = by_key.get(tuple(int(piece) for piece in match.group(3).split("-")))
        if not target or not target["numbered"]:
            continue
        number = ordinal_of(match.group(2)) or 0
        labels = target["points"].get(number, set())
        for piece in re.split(r", | і | та | або ", match.group(1).strip()):
            for label in resolve_labels(piece.strip(), labels):
                found.append({"line": line_no, "article": article["code"], "kind": "crossPoint", "part": number,
                              "point": label, "exists": label in labels})
    return found


def resolve_labels(piece: str, labels: set) -> list[str]:
    """«4-1» is a point if the part has it; otherwise «1-3» is a run and its two ends are checked."""
    piece = piece.replace(" - ", "-")
    if piece in labels or "-" not in piece:
        return [piece]
    ends = piece.split("-")
    if len(ends) == 2 and int(ends[0]) < int(ends[1]):
        return ends
    return [piece]


def reference_of(link: dict, anchors: dict, known: set, in_force: set, struck_notes: set) -> dict:
    plain = lowered(link["text"])
    at = anchors.get(link["anchor"])
    record = {
        "line": link["line"], "from": link["from"], "text": link["text"], "anchor": link["anchor"],
        "kind": "other", "named": 0, "namedHigh": 0, "state": "none",
        "anchorLine": at["line"] if at else 0, "anchorAt": at["code"] if at else 0,
        "anchorKind": at["kind"] if at else "missing", "anchorStruck": at["struck"] if at else 0,
        "partNamed": 0, "partAt": at["part"] if at else 0,
        "partsNumbered": bool(at and at["article"] and at["article"]["numbered"]),
    }
    token = None
    in_text = ARTICLE_IN_TEXT_RE.findall(plain.replace(" - ", "-"))
    bare = plain.replace(" ", "")
    if len(in_text) == 1:
        record["kind"], token = "article", in_text[0]
    elif len(in_text) > 1:
        record["kind"] = "several"
    elif BARE_RE.match(bare):
        if at and (at["kind"] == "heading" or at["struck"]):
            record["kind"], token = "bareArticle", bare
        else:
            record["kind"] = "point"
    elif PART_WORD_RE.match(plain):
        record["kind"] = "part"
    if token is not None:
        whole = tuple(int(piece) for piece in token.split("-"))
        run = split_token(token, known | struck_notes)
        lo, hi = run if run else (whole, whole)
        if len(lo) > 3 or len(hi) > 3:
            raise ParseError(f"line {link['line']}: article token {token}")
        record["named"], record["namedHigh"] = code_of(lo), code_of(hi)
        states = ["inForce" if k in in_force else "excluded" if (k in known or k in struck_notes) else "absent" for k in (lo, hi)]
        record["state"] = states[0] if states[0] != "inForce" else states[1]
    named_parts = PART_NAMED_RE.findall(plain)
    before_article = plain.split("стат")[0]
    if len(named_parts) == 1 and plain.startswith("частин") and not re.search(r"\d| - |,| і | та ", before_article):
        record["partNamed"] = ordinal_of(named_parts[0]) or 0
    return record


def reference_tallies(references: list[dict], self_refs: list[dict], duplicates: list[dict]) -> dict:
    by_kind: dict[str, int] = defaultdict(int)
    for r in references:
        by_kind[r["kind"]] += 1
    numbered = [r for r in references if r["kind"] in ("article", "bareArticle")]
    return {
        "byKind": dict(sorted(by_kind.items())),
        "notInForce": [[r["line"], r["named"] if r["named"] == r["namedHigh"] or r["state"] != "inForce" else r["namedHigh"]] for r in numbered if r["state"] != "inForce"],
        "anchorMissing": [r["line"] for r in references if r["anchorKind"] == "missing"],
        "anchorElsewhere": [[r["line"], r["named"], r["anchorAt"]] for r in numbered
                            if r["state"] == "inForce" and r["anchorKind"] != "missing" and r["anchorAt"] != r["named"]],
        "partElsewhere": [[r["line"], r["partNamed"], r["partAt"]] for r in references
                          if r["partNamed"] and r["partAt"] and r["anchorKind"] == "body" and r["partNamed"] != r["partAt"]
                          and r["kind"] in ("part", "article") and (r["kind"] == "part" or r["anchorAt"] == r["named"])],
        "selfChecked": len(self_refs),
        "selfMissing": [[r["line"], r["part"], r["point"]] for r in self_refs if not r["exists"]],
        "duplicatePoints": [[r["line"], r["point"]] for r in duplicates],
    }


class ParseError(ValueError):
    pass


def parse_key(raw: str) -> tuple[int, ...]:
    parts = tuple(int(piece) for piece in re.split(r"\s*-\s*", raw) if piece)
    if not parts or len(parts) > 3 or any(part <= 0 for part in parts):
        raise ParseError(f"article key: {raw}")
    return parts


def code_of(key: tuple[int, ...]) -> int:
    a = key[0]
    b = key[1] if len(key) > 1 else 0
    c = key[2] if len(key) > 2 else 0
    if b >= 100 or c >= 100:
        raise ParseError(f"article key does not fit the code: {key}")
    return a * 10000 + b * 100 + c


def soften(line: str) -> str:
    text = (
        line.replace("’", "'")
        .replace("‘", "'")
        .replace("ʼ", "'")
        .replace("`", "'")
    )
    text = LINK_RE.sub(r"\1", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\\", "")
    text = text.lower()
    text = re.sub(r"[^0-9a-zа-яіїєґ'\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def git_head(path: Path) -> str:
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def number_pins(lines: list[str]) -> list[dict]:
    """Pinned wordings: the softened line must match, and the words it captures must be the pinned ones."""
    found: list[dict] = []
    for line_no, name, wording, words, values in PINS:
        soft = soften(lines[line_no - 1])
        match = re.search(wording, soft)
        if not match:
            raise ParseError(f"line {line_no}: {name} is worded differently: {soft}")
        if list(match.groups()) != list(words):
            raise ParseError(f"line {line_no}: {name} captured {match.groups()}")
        found.append({"line": line_no, "name": name, "words": list(words), "values": list(values)})
    return found


def check_guards(lines: list[str]) -> list[dict]:
    """A wording that must stand on exactly the pinned lines of the text, notes aside."""
    found: list[dict] = []
    for name, wording, expected in GUARDS:
        hits = [n for n, line in enumerate(lines, 1) if not line.lstrip().startswith(">") and re.search(wording, soften(line))]
        if hits != list(expected):
            raise ParseError(f"guard {name}: lines {hits}")
        found.append({"name": name, "lines": hits})
    return found


def check_blocks(lines: list[str]) -> list[dict]:
    """The body lines between two lines of the text, notes and anchors aside, are exactly the pinned ones."""
    found: list[dict] = []
    for name, first, last, expected in globals().get("BLOCKS", []):
        hits = [
            n for n in range(first, last + 1)
            if lines[n - 1].strip() and not lines[n - 1].lstrip().startswith(">") and not ANCHOR_RE.match(lines[n - 1])
        ]
        if hits != list(expected):
            raise ParseError(f"block {name}: lines {hits}")
        found.append({"name": name, "lines": hits})
    return found


def tallies(data: dict) -> dict:
    return reference_tallies(data["references"], data["selfReferences"], data["duplicatePoints"])


def check_corpus(data: dict) -> None:
    if data["counts"] != EXPECTED_COUNTS:
        raise ParseError(f"counts changed: {data['counts']}")
    if data["tallies"] != EXPECTED_TALLIES:
        raise ParseError(f"tallies changed: {data['tallies']}")


def self_test() -> None:
    known = {(41,), (41, 1), (39,)}
    assert split_token("41-1", known) == ((41, 1), (41, 1))
    assert split_token("39-41", known) == ((39,), (41,))
    assert split_token("7-9", known) is None
    assert ordinal_of("третьою") == 3 and ordinal_of("дванадцятій") == 12 and ordinal_of("цієї") is None
    text = [
        "###### Стаття 1. Перша",
        '<a id="n1"></a>',
        "1\\. Частина перша.",
        '<a id="n2"></a>',
        "2\\. Частина друга, [частиною першою](#n2) цієї статті, [статті 3](#n9), пунктом 2 частини першої цієї статті.",
        '<a id="n9"></a>',
        "> {Статтю 3 виключено на підставі Закону}",
    ]
    walked = walk_references(text, True)
    first, second = walked["references"]
    assert (first["partNamed"], first["partAt"]) == (1, 2)
    assert (second["named"], second["state"], second["anchorStruck"]) == (30000, "excluded", 30000)
    assert [(r["kind"], r["exists"]) for r in walked["selfReferences"]] == [("part", True), ("part", True), ("point", False)]


STATE = {"inForce": "inForce", "excluded": "excluded", "absent": "absent", "none": "none"}


def lean_bool(value: bool) -> str:
    return "true" if value else "false"


def lean_list(values: list) -> str:
    return "[" + ", ".join(str(v) for v in values) + "]"


def lean_pairs(values: list) -> str:
    return "[" + ", ".join("(" + ", ".join(str(x) for x in v) + ")" for v in values) + "]"


def emit_lean(data: dict) -> str:
    t = data["tallies"]
    missing = [[line, part] for line, part, _ in t["selfMissing"]]
    lines = [
        f"import {LIB}.Basic",
        "",
        "set_option maxHeartbeats 0",
        "set_option maxRecDepth 100000",
        "",
        f"namespace {LIB}.Generated",
        "",
        f"open {LIB}",
        "",
        f"/- Corpus commit `{data['corpusCommit']}`. -/",
        "",
        "/-- Every link of the text to an anchor of the same text. `named`: the article the words of",
        "the link name (its code; 0 if they name none). `anchorAt`: the article the anchor stands",
        "in. `partNamed`, `partAt`: the part the words name and the part the anchor stands in. -/",
        "def references : List Ref := [",
        *[
            f"  {{ line := {r['line']}, source := {r['from']}, kind := .{r['kind']}, named := {r['named']}, "
            f"state := .{r['state']}, anchorAt := {r['anchorAt']}, anchorBody := {lean_bool(r['anchorKind'] == 'body')}, "
            f"partNamed := {r['partNamed']}, partAt := {r['partAt']}, counted := {lean_bool(not r['partsNumbered'])} }},"
            for r in data["references"]
        ],
        "]",
        "",
        "/-- Every «частиною … цієї статті», «пунктом … частини … цієї статті», «пунктом … цієї",
        "частини», and the same about another article («… статті N цього Кодексу», `other`), where",
        "the article spoken of numbers its parts: does the part, or the point, exist. -/",
        "def selfReferences : List SelfRef := [",
        *[
            f"  {{ line := {r['line']}, article := {r['article']}, part := {r['part']}, point := {lean_bool(r['kind'] in ('point', 'crossPoint'))}, other := {lean_bool(r['kind'].startswith('cross'))}, "
            f"found := {lean_bool(r['exists'])} }},"
            for r in data["selfReferences"]
        ],
        "]",
        "",
        "/-- Lines where a part has a second point with a number it already has. -/",
        f"def duplicatePoints : List Nat := {lean_list([line for line, _ in t['duplicatePoints']])}",
        "",
        *[
            x
            for pin in data["pins"]
            for x in (f"/-- Line {pin['line']}: {' / '.join(pin['words'])}. -/", f"def {pin['name']} : List Nat := {lean_list(pin['values'])}")
        ],
        *([""] if data["pins"] else []),
        f"theorem reference_count : references.length = {len(data['references'])} := rfl",
        f"theorem self_reference_count : selfReferences.length = {len(data['selfReferences'])} := rfl",
        "",
        "/-- Links whose words name an article that is not in force: the line and the article. -/",
        "theorem named_articles_not_in_force :",
        "    (references.filter (·.namesDead)).map (fun r => (r.line, r.named)) =",
        f"      {lean_pairs(t['notInForce'])} := by",
        "  decide",
        "",
        "/-- Links whose words name an article in force while the anchor stands in another article. -/",
        "theorem anchors_in_another_article :",
        "    (references.filter (·.anchorElsewhere)).map (fun r => (r.line, r.named, r.anchorAt)) =",
        f"      {lean_pairs(t['anchorElsewhere'])} := by",
        "  decide",
        "",
        "/-- Links whose words name one part while the anchor stands in another: the line, the part",
        "named, the part the anchor stands in. Only articles that number their parts. -/",
        "theorem parts_elsewhere :",
        "    ((references.filter (fun r => r.partElsewhere && !r.counted)).map (fun r => (r.line, r.partNamed, r.partAt))) =",
        f"      {lean_pairs([x for x, r in zip(t['partElsewhere'], data['partElsewhereCounted']) if not r])} := by",
        "  decide",
        "",
        "/-- The same for articles that do not number their parts, where a part is a count of paragraphs. -/",
        "theorem parts_elsewhere_by_count :",
        "    ((references.filter (fun r => r.partElsewhere && r.counted)).length) =",
        f"      {sum(1 for r in data['partElsewhereCounted'] if r)} := by",
        "  decide",
        "",
        "/-- Self-references to a part or a point the article does not have: the line and the part. -/",
        "theorem self_references_missing :",
        "    (selfReferences.filter (fun r => !r.found)).map (fun r => (r.line, r.part)) =",
        f"      {lean_pairs(missing)} := by",
        "  decide",
        "",
        *EXTRA_LEAN,
        f"end {LIB}.Generated",
        "",
    ]
    return "\n".join(lines)


def build(corpus: Path, skeleton: Path) -> dict:
    self_test()
    if git_head(corpus) != CORPUS_COMMIT:
        raise SystemExit("source-of-truth HEAD is not the pinned commit")
    if git_head(skeleton) != SKELETON_COMMIT:
        raise SystemExit("skeleton HEAD is not the pinned commit")
    act = corpus / "acts" / ACT_DIR
    meta = json.loads((act / "meta.json").read_text(encoding="utf-8"))
    if sha256(act / "source.htm") != SOURCE_SHA256 or meta["sha256"] != SOURCE_SHA256:
        raise SystemExit("source.htm hash does not match the pin")
    if meta["nreg"] != NREG or meta["edition_date"] != EDITION_DATE:
        raise SystemExit("meta.json does not match the pin")
    text_path = act / "text.md"
    lines = text_path.read_text(encoding="utf-8").splitlines()
    parsed = walk_references(lines, TITLE_ON_NEXT_LINE, BODY_NOTES)
    if len(parsed["headings"]) != EXPECTED_ARTICLES:
        raise ParseError(f"heading count {len(parsed['headings'])}")
    check_headings_against_skeleton(parsed["headings"], skeleton)
    for r in parsed["references"]:
        del r["text"]
    data = {
        "corpusCommit": CORPUS_COMMIT,
        "skeletonCommit": SKELETON_COMMIT,
        "nreg": NREG,
        "editionDate": EDITION_DATE,
        "sourceSha256": SOURCE_SHA256,
        "textSha256": sha256(text_path),
        "articleCount": len(parsed["headings"]),
        "struckNotes": parsed["struckNotes"],
        "references": parsed["references"],
        "selfReferences": parsed["selfReferences"],
        "duplicatePoints": parsed["duplicatePoints"],
        "pins": number_pins(lines),
        "guards": check_guards(lines),
        "blocks": check_blocks(lines),
    }
    data["counts"] = {
        "reference": len(data["references"]),
        "selfReference": len(data["selfReferences"]),
        "pin": len(data["pins"]),
    }
    data["tallies"] = tallies(data)
    by_line = defaultdict(list)
    for r in data["references"]:
        by_line[r["line"]].append(r)
    data["partElsewhereCounted"] = [
        next(not r["partsNumbered"] for r in by_line[line] if r["partNamed"] == named and r["partAt"] == at)
        for line, named, at in data["tallies"]["partElsewhere"]
    ]
    check_corpus(data)
    return data


def check_headings_against_skeleton(headings: list[dict], skeleton: Path) -> None:
    """The headings of the text are the articles of the skeleton, in order, with the same codes."""
    saved = json.loads((skeleton / "data" / "skeleton.json").read_text(encoding="utf-8"))
    act = next(item for item in saved["acts"] if item["slug"] == SKELETON_SLUG)
    if act["lean"] != SKELETON_LEAN or [a["code"] for a in act["articles"]] != [h["code"] for h in headings]:
        raise ParseError("the headings are not the articles of the skeleton")


def write_outputs(data: dict) -> None:
    data_path = ROOT / "data" / "references.json"
    lean_path = ROOT / LIB / "Generated.lean"
    data_path.parent.mkdir(parents=True, exist_ok=True)
    data_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lean_path.write_text(emit_lean(data), encoding="utf-8")


def main() -> None:
    corpus = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CORPUS
    skeleton = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_SKELETON
    data = build(corpus, skeleton)
    write_outputs(data)
    print(data["counts"])
    print(data["tallies"])


if __name__ == "__main__":
    main()
