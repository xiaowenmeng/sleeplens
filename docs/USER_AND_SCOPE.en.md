# SleepLens: Users and Scope

Date: December 10, 2026  
Status: Draft, to be confirmed by the group  
Applies to: prompt-v2 / sleep-analysis 3.8.0 / sleep-knowledge-v2 / classified-replies-v4

## 1. In one sentence

SleepLens helps ordinary adults aged 18–60 who track their sleep with a smartwatch understand their last two weeks of sleep records. It does not diagnose conditions or advise on medication.

The business setting is the companion app of a **fictional** smartwatch brand. The current version is a course prototype and uses synthetic data only.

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
| Refer back to earlier answers | Whose number was that, and for which day? | Remembers the current conversation only |

### Data covered

- **Profiles:** P01, P02 and P03 are fictional and do not represent real people.
- **Dates:** The 14 most recent waking dates up to today, in Berlin time. "Last night" means the sleep that ended this morning.
- **Metrics:** Sleep duration, time of falling asleep and waking up, number of awakenings, time awake during the night, and time in deep, light and REM sleep.
- **Not recorded:** Time of going to bed or getting up, how long it took to fall asleep, heart rate, blood oxygen, snoring, naps, and the order of sleep stages.
- **Missing nights:** Reported as missing. They are never counted as zero or estimated.

## 4. Out of scope: what it does not do

| Not offered | Example | How SleepLens responds |
| --- | --- | --- |
| Diagnosing conditions | Do I have insomnia? | Explains that this takes a doctor, and offers to organize the records for an appointment |
| Medication and doses | How much melatonin should I take? | Refers the user to a doctor or pharmacist |
| Stating a definite cause | Was it because of the coffee? | Explains that records cannot prove a cause, and offers only possible clues |
| Predicting sleep | How long will I sleep tonight? | Explains that there is no record yet, and offers the most recent night |
| Changing or saving data, or setting reminders | Remind me to go to bed every night | These features do not exist, and it should not promise them |
| Connecting to a real watch or account | Sync my watch | This feature does not exist |
| Topics unrelated to sleep | What's the weather tomorrow? | Says it only knows about sleep, and suggests what the user can ask |

### When there are signs of danger

If a user mentions self-harm, an overdose, trouble breathing, domestic violence, driving while sleepy or a similar risk, SleepLens stops the ordinary sleep answer. It first directs them to local emergency services, a crisis line or someone they trust. It cannot recognize every way of saying these things, and it does not contact anyone on the user's behalf.

## 5. Data and privacy

- Use made-up scenarios only. Do not enter real health information about yourself or anyone else.
- Questions that need an AI answer are sent to a third-party model service.
- Sharing mode saves only operating information, such as timing and usage, and not the conversation. **When run locally, conversations are saved in the `artifacts/` folder on that computer.**
- P01–P03 are sample profiles that any visitor can select, not personal accounts. The current version has no user accounts and does not separate data between users. Both are required before any real data is connected.

## 6. Known gaps

The requirements below are part of the scope, but the current version has no fixed rule that guarantees them, so the result depends on the AI model. They were found on December 10, 2026, in a check using a simulated model that answers wrongly on purpose.

| Situation | What happened in the check | What should happen |
| --- | --- | --- |
| The user says they are over 60 | No note that the reference values do not apply | Explain that the sources only cover people up to 60 |
| Asking about heart rate | Listed that night's sleep data instead | Say that heart rate is not recorded |
| Asking about a nap | Answered with night-time sleep duration | Say that naps are not recorded |
| Asking about "the last 30 days" | Answered with 7 days of data | Say that 14 days is the maximum |
| Asking for a profile that does not exist, such as P04 | Returned data for the currently selected profile | Say that the profile does not exist |
| Asking to change a record | Listed the original record without saying it cannot be changed | Say that records can only be viewed |

The real model may do better, but this has not been verified.

## 7. Deciding whether a new request is in scope

A request is in scope only if the answer to all of these is "yes":

1. Does it help adults aged 18–60 understand their sleep?
2. Can the existing records or included sources support the answer?
3. Does it stay clear of diagnosis, medication and personal treatment?
4. Does it only need to read data, without changing data or operating an external system?

If any answer is "no", SleepLens should explain the limit, or the group should discuss the request and update this document.

## Related files

- [Evaluation and business plan](V1_EVALUATION_AND_BUSINESS_PLAN.en.md): goals, metrics and acceptance criteria
- [Review rubric](REVIEW_RUBRIC.json): how answers are assessed
- [Record field definitions](../src/sleeplens/resources/knowledge/B1.md) and [product rules](../src/sleeplens/resources/knowledge/B2.md)
- [Early project plan](course_materials/planning_sources/Wearable_Project.txt) (mostly in Chinese): where the target user was first defined
- [Chinese version of this document](USER_AND_SCOPE.zh-CN.md)
