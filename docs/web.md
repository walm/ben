# Web search and pages

Ben can search the web and read pages. Both work with every model, as long as the search has somewhere to run.

| Tool | What it does | Where it runs |
| --- | --- | --- |
| `web_search` | Finds current facts, versions and documentation | Your model's provider, or your own command |
| `web_fetch` | Reads one page as plain text | Your computer, or your own command |

Just ask: **What changed in the newest Node.js release?** Ben lists the sources it used. Run `/web` in chat or `ben web` in a shell to see what is on.

## Search with your provider

ChatGPT, Grok, OpenAI, Anthropic, Gemini, OpenRouter and xAI have their own search. It needs no extra key and is on by default. Turn it off or on for one provider:

```sh
ben web disable grok
ben web enable grok
ben web disable search
```

The last line turns it off for all of them. In chat, use `/web` in place of `ben web`.

- **A search can cost extra.** Most providers charge a small fee per search on top of the tokens. `/stats` counts the tokens of each search but not that fee, so provider search is off under `--max-cost`.
- Each search is a separate request to your chat's model. Ben sends the query, not your conversation.
- Some models and accounts can't search. Ben then tells the model why, and the chat goes on.
- OpenCode and [servers you added](getting-started.md) have no search. Give them your own command.

## Use your own commands

Replace either tool with a program on your computer. This gives local models search too. For example, with [elmee-web-tools](https://github.com/elmyx-labs/elmee-web-tools) installed:

```sh
ben web use search web_search -q {query}
ben web use fetch web_fetch {url}
```

Ben puts the search text in place of `{query}` and the address in place of `{url}`. Without a placeholder, the value goes last. Your search command replaces provider search for every model.

If a command needs an API key, pass the variable by name:

```sh
ben web use search --env BRAVE_API_KEY web_search -q {query}
```

Set the variable before you start Ben. It is not saved, and other commands don't get it.

- A command prints its result to standard output. Anything else than exit code 0 counts as a failure, and the model sees the error text.
- It has 60 seconds and 5 MiB. Ben starts it without a shell, so a query can't run other commands.
- Ben can open any address your search command prints without asking you again.
- Your fetch command reaches whatever it allows itself, including private addresses. Ben's own protection below only covers the built-in reader.

Go back with `ben web reset search` or `ben web reset fetch`.

## Approve sites

A web page can contain text that tries to trick a model into sending your data somewhere, for example in an address. That is why Ben asks before the model opens a new site.

| Address | Ben |
| --- | --- |
| You wrote it in your prompt | Opens it |
| A search returned it | Opens it |
| On a site you allowed | Opens it |
| Anything else | Asks. Yes allows that site for the rest of the chat |

Allow a site and its subdomains for good, or take it back:

```sh
ben web allow docs.python.org
ben web forget docs.python.org
```

[Full mode](tools.md#review-an-action) opens every public site without asking. Without a terminal, Ben refuses instead of asking. [Subagents](isolation.md#ask-other-models) can search and open what the chat may open, but they can't ask. This also works in read-only mode, because reading a page changes nothing on your computer.

**Searches are never confirmed.** The search text goes to your provider, or to the service your command uses.

## What the built-in reader does

- It turns HTML into text with headings, lists, code and links, and leaves out menus and scripts. It also reads plain text, Markdown, JSON and XML. It can't read PDFs or pages that need JavaScript or a login.
- Long pages come in parts of about 28 KB. The model can jump to a line or ask for lines that contain a word.
- It refuses addresses on your computer or a private network, also when a public name or a redirect points there. Use Bash for a local server.
- It follows redirects within a site. Another site needs its own approval.
- It uses your proxy variables, such as `https_proxy`. The proxy then looks up names, so it also decides which addresses are private.

## Turn it off

```sh
ben web disable fetch
ben --no-web
```

`--no-web` starts without both tools. To block single requests, write a [hook](hooks.md) for `web_search` or `web_fetch`.

Type `web` in `ben --demo` to see a made-up search.

[Tools and approvals](tools.md) · [All guides](README.md)
