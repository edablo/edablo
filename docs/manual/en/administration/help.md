<!-- covers:  -->
# Help in the panel

The question mark **Help** in the top bar opens this manual inside the panel. It has two halves: the guide, which you read, and the Help assistant, which answers questions from the same manual.

| Part | Who has it | Costs money |
|---|---|---|
| **Guide** | Every signed-in person | No |
| **Ask** | Owners and designers, when AI is switched on | Yes, a little for each question |

People who cannot ask see only the guide, without the two tabs.

## Read the guide

1. Click **Help**. You see all chapters in the order of the table of contents.
2. Type in **Search the guide…**. The search looks at the whole text, not only at the titles. The line under a title shows the place it found.
3. Click a chapter. It opens in a window. Links to other chapters open in the same window. **Esc** or **Close** closes it.

The guide has no pictures. The pictures are in the documentation on the web and in the PDF. The manual is in English.

An owner also finds **Show getting started guide** there. It repeats the [guided tour](../getting-started.md#the-guided-tour).

## Ask a question

1. Click **Help**, then **Ask**.
2. Write your question in **Ask the Help...** and press Enter or **Send**. Shift+Enter makes a new line.
3. Read the answer. Under it stand its sources. Click a source to open that place in the manual.

You may ask in any language, and the answer comes in your language. The names of buttons stay as they are in the manual. You can go on asking: "And how do I undo that?" is understood together with the question before it. The conversation is gone when you reload the page.

Good questions name what you want to do:

- "How do I hide the field Margin from drivers?"
- "How do I show only open bookings on a page?"
- "What is the difference between a data token and a personal token?"

## Where the answers come from

Help answers from this manual, which belongs to the version of edablo you use. For each question it looks for the sections that fit and gives only those to the AI. When they do not answer the question, the AI may search the manual up to three more times.

- If the manual does not describe something, Help says so. It does not guess how edablo works.
- General knowledge, for example what a median is, is marked as **General background**.
- Help does not see your data. It does not know your tables, pages, roles or records.

AI can be wrong. Check the source before you change something important.

## Help or the AI assistant

| You want to | Use |
|---|---|
| Know how something in edablo works | **Help** |
| Ask about your records, or have a page prepared | The button **Assistant**: see [AI assistant](ai-assistant.md) |
| Let your own AI answer from this manual | [Connect your AI (MCP)](../connect-your-ai.md), or the addresses below |

## Switch it on

**Ask** works when the owner turned on **AI features are available in this workspace** in **Workspace → AI**: see [AI](ai.md). The guide always works.

On your own server, AI also needs a key. The person who runs the server writes it in the file `.env` and runs `sudo docker compose up -d` (a plain `restart` does not read the file again):

| Setting in `.env` | What it does |
|---|---|
| `ANTHROPIC_API_KEY` | Your own key for Anthropic. Without it **Ask** answers that AI is not set up. How to get one: [Integrations](integrations.md#ai). |
| `HELP_MODEL` | The AI model that answers. Empty: `claude-sonnet-5-6`. A smaller model is cheaper, a larger one is more careful. |
| `EDABLO_DOCS_URL` | The address of your copy of the documentation on the web. When it is set, the window of a chapter has a link **Open in the documentation**. Empty: no link. |

## What a question costs

A question costs about one to two US cents with the standard model (measured in December 2026; Anthropic's prices can change). A question is one request to the AI, and one more for each time the AI searches the manual again. So a question in another language than English often counts as two requests in **Calls per day**.

On your own server you pay Anthropic with your own key. On an installation that we host, the question uses the AI credits set for your company.

Help uses the same budgets as all other AI features. The owner sets them in [Workspace → AI](ai.md#daily-budgets). When a budget is used up, **Ask** says so, and the guide goes on working.

## The manual for your own AI

A program with a [personal token](api-access.md#personal-tokens) can search this manual too. The token may be of either kind, and the manual holds nothing about your company.

| Address | What it returns |
|---|---|
| `GET /api/docs/search?q=hide field from role&limit=5` | The sections that fit best, each with its chapter, heading and text. At most 10. |
| `GET /api/docs/page?path=views/kanban.md` | One whole chapter |
| `GET /api/docs/page` | The list of all chapters |

Search with English words, because the manual is in English.
