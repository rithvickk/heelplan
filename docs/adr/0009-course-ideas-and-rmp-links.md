# 9. Suggest real courses for open slots; link to Rate My Professors, don't scrape it

**Status:** accepted (v0.6.0)

## Context

Plans showed open slots as rules ("any FC-AESTH course", "Free elective"), which left
students to search a 7,000-course catalog themselves. Students also asked to see
professor ratings for the courses they hadn't picked yet.

## Decision

- **Step 6 of the planner, "Suggest":** each placeholder gets up to five real courses
  that can be taken that semester (offered that season, prerequisites done by then, not
  already taken or planned). Courses that also satisfy another open requirement rank
  first and say so ("Also counts for: Power and Society"). Gen-ed and free-elective ideas
  are spread across departments; major electives stay in the major's department. Free
  electives that fill a 1-2 credit gap suggest 1-2 credit courses. Electives the planner
  picked itself ("swappable") get same-size alternatives the same way.
- **Rate My Professors:** each idea links to a web search for ratings that mention the
  course at UNC, plus its catalog entry. HeelPlan does not fetch or show ratings: RMP has
  no public API, its terms prohibit scraping, and HeelPlan doesn't know who teaches each
  section (section data is simulated, ADR 0003).

## Consequences

- Ranking is a heuristic (tech debt #26), not popularity or seat availability.
- Requirement-to-course matches are cached on the planner, since the catalog never
  changes while it runs. Plans got faster overall (about 0.2 s for a double major).
- Fixed along the way: prerequisite "cost" now counts only the cheapest way to qualify,
  not every course in the prerequisite tree, so electives needing nothing new win over
  ones that pull in an unrelated course (PHYS 118 for COMP 447).
