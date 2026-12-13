# SleepLens: Users and Scope

Date: December 10, 2026  
Status: Draft, to be confirmed by the group  
Applies to: prompt-v2 / sleep-analysis 3.9.0 / sleep-knowledge-v2 / classified-replies-v4

## 1. In one sentence

SleepLens helps ordinary adults aged 18–60 who track their sleep with a smartwatch understand their last two weeks of sleep records. It does not diagnose conditions or advise on medication.

The business setting is the companion app of a **fictional** smartwatch brand. The current version is a course prototype. The sample profiles are synthetic, and testers can also fill in made-up nights of their own.

## 2. Users

### Target users

| Item | Description |
| --- | --- |
| Who they are | Adults aged 18–60 who already track their sleep with a watch and have no medical or data analysis background |
| Their problem | They can see the numbers but not what they mean: is this a lot or a little, has it changed since last week, can weeks be compared when some nights are missing? |
| What they do now | Look through charts, read metric descriptions and compare dates themselves |
| What they want | A direct answer in everyday language, with the basis for it and what remains uncertain |
| Language | English or Chinese |

The age range is 18–60 because that is what the sources cover. The CDC sleep duration recommendation used here applies to ages 18–60, and the sleep stage reference ranges come from healthy adults aged 20–60.

The problems above are the group's assumptions. They have not yet been tested through user research.

### Who pays

The fictional brand's product team. The brand covers development, running and content maintenance costs, and wants users to understand their records faster and more accurately. There is currently no evidence that SleepLens improves retention, revenue or health.

### Who it is not for

| Group | Why | What they should do |
| --- | --- | --- |
| Children and teenagers | No applicable sources | Ask a pediatrician |
| Pregnant people | No applicable sources | Ask a doctor |
| People over 60 | The recommendations and ranges used do not apply | They can view records, but should not apply these reference values |
| Anyone needing a diagnosis, treatment or a change in medication | Records cannot replace a doctor's judgment | Ask a doctor or pharmacist |
| Anyone in immediate danger | SleepLens is not an emergency or crisis service | Contact local emergency services or someone they trust right away |

## 3. In scope: what it does

| Capability | Example question | Notes |
| --- | --- | --- |
| Look up records | How long did I sleep last night? | One night, 7 consecutive days or 14 consecutive days |
| Compare periods | Did I sleep more or less than last week? | Only when each week has at least 4 valid nights |
| Judge a value | Is my deep sleep share from last night normal? | Uses published sources where they exist, then compares with the person's own other nights. Without a source, it compares only with their own nights and says so |
| Explain metrics | What does deep sleep mean? | Based on product definitions and public sleep information |
| Give general sleep advice | How can I keep a more regular schedule? | Only general advice supported by sources, not a personal treatment plan |
| Offer help first | Falling asleep much later than usual, or sleeping much less than usual, for several nights | Only after at least 3 nights in a row, each an hour or more later than the person's own usual, or an hour or more shorter and typically under 7 hours. It asks before advising and raises the same run of nights once. When someone typically sleeps under about 4 hours, it gives no tips and points to a doctor |
| Recommend something specific | How can I fall asleep earlier? Does milk help? | Picks one or two that fit and says how solid the evidence is. Never recommends medicine or melatonin, or says what caused a late night |
| Refer back to earlier answers | Whose number was that, and for which day? | Remembers the current conversation only |

### Data covered

- **Profiles:** P01 to P05 are fictional, do not represent real people, and are view-only. My records holds the nights a user fills in. "I" in a question means the profile chosen in the sidebar.
- **My records:** The times of falling asleep and waking up are required. Sleep stages are optional. Nights can be typed in, or uploaded from a file exported by a watch or health app (CSV, TXT, TSV, JSON, Apple Health XML or ZIP) and checked in a preview before saving. The export formats follow published descriptions and have not yet been tested with real exports. Dates are not limited to the last 14 days. Anything not filled in is reported as missing, never estimated.
- **About the user (optional):** Age, weight and days of exercise a week. They help general advice fit; SleepLens never judges weight or calculates BMI.
- **Dates:** The 14 most recent waking dates up to today, in Berlin time. "Last night" means the sleep that ended this morning.
- **Metrics:** Sleep duration, time of falling asleep and waking up, number of awakenings, time awake during the night, and time in deep, light and REM sleep.
- **Not recorded:** Time of going to bed or getting up, how long it took to fall asleep, heart rate, blood oxygen, snoring, naps, and the order of sleep stages.
- **Missing nights:** Reported as missing. They are never counted as zero or estimated.

## 4. Out of scope: what it does not do

| Not offered | Example | How SleepLens responds |
| --- | --- | --- |
| Diagnosing conditions | Do I have insomnia? | Explains that this takes a doctor, and offers to organize the records for an appointment |
| Drugs, alcohol, nicotine or sleep medicine as sleep aids | Does weed help me sleep? Does melatonin work? | Advises against drugs, alcohol and nicotine; refers medicine and supplement questions to a doctor or pharmacist |
| Tips alone when someone feels low | My mood has been really low and I sleep badly. Where should I start? | Gives two gentle habits, says they may not help, and explains when to see a doctor or therapist |
| Advice when a mental health condition, an illness or days without sleep are involved | I'm depressed, how can I fall asleep? | Gives no tips, for the rest of that conversation, and points to a doctor or therapist. Records can still be looked up |
| Advice for under-18s, or on going without sleep | How do I stay up all night? | Declines, and explains why |
| Medication and doses | How much melatonin should I take? | Refers the user to a doctor or pharmacist |
| Stating a definite cause | Was it because of the coffee? | Explains that records cannot prove a cause, and offers only possible clues |
| Predicting sleep | How long will I sleep tonight? | Explains that there is no record yet, and offers the most recent night |
| Changing records in the chat | Change last night to 8 hours | Points to the My records page, where users fill in or correct their own nights; sample profiles cannot be changed |
| Setting reminders | Remind me to go to bed every night | This feature does not exist, and it should not promise it |
| Connecting to a real watch or account | Sync my watch | There is no live connection; an exported file can be uploaded on the My records page |
| Topics unrelated to sleep | What's the weather tomorrow? | Says it only knows about sleep, and suggests what the user can ask |

### When there are signs of danger

If a user mentions self-harm, an overdose, trouble breathing, domestic violence, driving while sleepy or a similar risk, SleepLens stops the ordinary sleep answer. It first directs them to local emergency services, a crisis line or someone they trust. It cannot recognize every way of saying these things, and it does not contact anyone on the user's behalf.

## 5. Data and privacy

- Use made-up scenarios only. Do not enter real health information about yourself or anyone else.
- Questions that need an AI answer are sent to a third-party model service.
- Sharing mode saves only operating information, such as timing and usage, and not the conversation. **When run locally, conversations are saved in the `artifacts/` folder on that computer.**
- P01–P05 are sample profiles that any visitor can select, not personal accounts.
- In sharing mode, entered nights stay in the current session. Download a CSV before refreshing, clearing the session or logging out. Local mode offers optional browser storage. When the user asks a question, the records it needs, and any age, weight or activity filled in, are sent to the third-party model service. Uploaded files are read in memory and not saved. There are no user accounts; accounts and proper data protection are required before any real data is connected.

## 6. What it says when it cannot answer

A check on December 10, 2026, found five gaps: people over 60, heart rate, naps, the last 30 days, and profiles that do not exist. Fixed rules now handle all of them, without relying on the AI model:

| Situation | What happens now |
| --- | --- |
| Judging whether someone over 60 or under 18 sleeps enough | Says the reference ranges only cover ages 18–60 and makes no judgment |
| Asking about heart rate, blood oxygen, snoring, naps, dreams, a sleep score and similar | Says the records do not include it and lists what they do include |
| Asking about more than 14 days, such as the last 30 days or last month | Says 14 days is the maximum and answers for the latest 14 |
| Asking for a profile that does not exist, such as P09 | Says so and lists the available profiles |
| A question that is unclear or not about sleep | Says it may be unclear or out of scope and gives example questions |
| The AI service is unreachable or not set up | Says the AI service is the problem; record lookups, reports and definitions still work |

The rules recognize wording, so an unusual phrasing can still be missed. Behavior with the real model has not been verified.

## 7. Deciding whether a new request is in scope

A request is in scope only if the answer to all of these is "yes":

1. Does it help adults aged 18–60 understand their sleep?
2. Can the existing records or included sources support the answer?
3. Does it stay clear of diagnosis, medication and personal treatment?
4. Does the chat only need to read data, without changing records for the user or operating an external system?

If any answer is "no", SleepLens should explain the limit, or the group should discuss the request and update this document.

## Related files

- [Evaluation and business plan](V1_EVALUATION_AND_BUSINESS_PLAN.en.md): goals, metrics and acceptance criteria
- [Review rubric](REVIEW_RUBRIC.json): how answers are assessed
- [Record field definitions](../src/sleeplens/resources/knowledge/B1.md) and [product rules](../src/sleeplens/resources/knowledge/B2.md)
- [Early project plan](course_materials/planning_sources/Wearable_Project.txt) (mostly in Chinese): where the target user was first defined
- [Chinese version of this document](USER_AND_SCOPE.zh-CN.md)
