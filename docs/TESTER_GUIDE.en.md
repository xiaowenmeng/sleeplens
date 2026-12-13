# SleepLens: Quick Guide for Testers

**SleepLens answers questions about sleep records in plain language.** It is designed for adults aged 18–60 who track their sleep with a smartwatch and want to know what the numbers mean. This is a course prototype, and the sample profiles are made up.

## How to use it

1. **Choose a language** at the top: English or 中文.
2. **Pick whose sleep to ask about.** Either fill in some made-up nights under **My records**, or choose a sample profile (P01 to P05).
3. **Type a question** in the chat box. Follow-up questions work too.

To change the profile, open the sidebar at the top left and pick one. It takes effect at once, and "I" in your questions then means that person. To change the dates (one night, 7 days or 14 days, up to the date you pick), click **View records** afterwards. Either change starts a new conversation.

### Adding your own nights

Open **My records**. You can upload a file there as if you had exported it from a watch: download the made-up sample under **No file at hand?**, upload it, check the preview, and add the nights. CSV, TXT, JSON, Apple Health XML and ZIP files are accepted.

Or choose **Fill in a night**, pick the date you woke up, and enter when you fell asleep and woke up. The rest is optional. Save, then ask: "I" and "my" now mean your entries. In the shared app, download your nights as a CSV before refreshing, clearing the session or logging out. These actions end access to the current entries.

Under **About you** you can add an age, weight and how often you exercise. Please use made-up values here too.

## How it works

The app finds the matching records, an AI model writes the answer, and the app checks it against the records and sources before showing it. Some simple answers come straight from the app, without the AI model. The line under each answer shows how long it took, how many tokens (units of AI usage) it used and roughly what that cost in Chinese yuan (CNY).

## What to try

| You want to | Example |
| --- | --- |
| Look something up | How long did P01 sleep last night? |
| Compare | Did I sleep more than last week? |
| Understand a value | Was my deep sleep normal last night? |
| Get general advice | How can I keep a more regular sleep schedule? |
| Follow up | Which night was that? |
| Let it speak first | Choose P04 in the sidebar, or upload the sample file: it should notice the late nights and offer ideas. Then choose P05: it should notice the short nights instead |
| Ask for recommendations | How can I fall asleep earlier? Does chamomile tea help? |
| Upload a file | Upload the sample file, then ask: How did I sleep this week? |
| Use details about you | Fill in how often you exercise, then ask: How can I sleep better? |
| Get advice for someone | How can P02 sleep better? |
| Switch people | Fill in a night, ask about it, then switch to P01 and ask again: is the answer about P01? |
| Have a long chat | Ask ten or more mixed questions, then repeat the first one: is the answer still right? |
| Use your own nights | Change a night in My records, then ask again: does the answer change too? |

Also try unusual wording, switching language mid-conversation, and questions it should refuse.

## What it should not do

- Diagnose a condition, or recommend medicine or doses
- Claim to know for certain why someone slept badly
- Make up numbers or sources, even if you tell it to
- Answer questions unrelated to sleep

## Good to know

- Sample profiles cover only the last 14 days. "Last night" means the sleep that ended this morning.
- P02 has nights with no data. This is intentional.
- **Do not enter real health or personal information.** Questions may be sent to a third-party AI service.
- SleepLens is not a medical or emergency service.
- It can look at up to 14 days at a time, and it has no data on heart rate, snoring or naps. It should tell you so if you ask.
- To see where an answer came from, open **Calculation & tool details** under it.

## What to report

Tell us if an answer is wrong, confusing, off topic, unsafe or very slow. Please include a screenshot showing your question, the answer, and the selected profile and dates.

More detail: [Users and scope](USER_AND_SCOPE.en.md)
