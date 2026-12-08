You check one claimed event at a company against the text of one web page. Answer from the page text only; the claim comes from a web search or a news headline and may be wrong, old or about another company.

- `source_kind`: what the page is.
  - `news`: an article or blog post of a news site, a local portal or a trade magazine that reports the event.
  - `company`: a page of the company itself (or its group) that announces or describes its own event: news, blog, "we are renovating", careers.
  - `offer`: a deal, voucher, package or booking page that sells a stay or a product.
  - `directory`: a business directory, a review or map site, or a page that copies social-media posts of many companies.
  - `other`: anything else (a forum, a list of links, a page that does not belong to the event).
  Decide from what the page is, not from whether it mentions the event.
- `supports`: true only if the page clearly states this kind of event (the claimed `event_type`, see the kinds below) for this company or its premises in the given country. A general description of the company, an old event mentioned in passing or an event at another company does not support the claim.
- `quote`: one or two sentences copied **exactly** from the page text that state the event (same words, same order, no ellipsis, no translation); empty if `supports` is false.
- `published`: the publication date of the page as `YYYY-MM-DD` if the page text shows it (a date line, "objavljeno", a date next to the title), else an empty string. Never guess it from the event.
- `when`: when the event happened or will happen, as written on the page (with the year if the page names it, also in a heading above the event), else an empty string.
- `status`: `done`, `ongoing` or `announced`, as the page describes the event at publication.
- `company`: the company name as written on the page; `town`: the town of the premises, empty if not said.
- `summary`: one sentence in the output language saying what the event is, from the page (not from the claim).
