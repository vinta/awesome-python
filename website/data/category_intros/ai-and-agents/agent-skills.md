For Python agent skills, pick Django AI Skills to review Django code and Sentry Skills to trace N+1 queries. To rethink a plan or cut over-engineering, use HAL 9000.

How to choose:

- Rethinking a plan or cutting over-engineered code: hal-9000
- Reviewing Django code: django-ai-plugins
- Tracking down N+1 queries in Django: sentry-skills
- Training a classifier: scientific-agent-skills
- Writing a standalone script: trailofbits-skills

### HAL 9000

Pick HAL 9000 to make your agent rethink, research, and simplify, in any project. Before you add a plugin system to your CLI, ask your agent to use [rethink](https://github.com/vinta/hal-9000/blob/main/skills/rethink/SKILL.md) to check whether the plan solves the right problem, the right way, and as simply as possible. [best-practices](https://github.com/vinta/hal-9000/blob/main/skills/best-practices/SKILL.md) searches the web for the recommended way and common gotchas. [fuck-over-engineering](https://github.com/vinta/hal-9000/blob/main/skills/fuck-over-engineering/SKILL.md) ranks what to cut in your codebase and deletes only what you pick, and [refactor-agents-md](https://github.com/vinta/hal-9000/blob/main/skills/refactor-agents-md/SKILL.md) keeps every line of your CLAUDE.md or AGENTS.md worth its always-loaded cost.

### Django AI Skills

Point [django-reviewer](https://github.com/vintasoftware/django-ai-plugins/blob/main/skills/django-reviewer/SKILL.md) at your new Django view to check if it follows the project's conventions.

### Sentry Skills

If a page runs 101 queries to list 100 users, use [django-perf-review](https://github.com/getsentry/skills/blob/main/skills/django-perf-review/SKILL.md) to trace the extra queries from the view to the template.

### Scientific Agent Skills

If you scale features before training a classifier, use the [scikit-learn](https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/scikit-learn/SKILL.md) skill to put both steps in the same pipeline.

### Trail of Bits Skills Marketplace

For a standalone Python script, use [modern-python](https://github.com/trailofbits/skills/blob/main/plugins/modern-python/skills/modern-python/SKILL.md) to declare dependencies inline with PEP 723.
