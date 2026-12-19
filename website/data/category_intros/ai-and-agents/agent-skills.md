For Python agent skills, pick wshobson/agents to write tests and Django AI Skills to review Django code. If you suspect N+1 queries, use Sentry Skills.

How to choose:

- Writing tests with pytest: wshobson-agents
- Reviewing Django code: django-ai-plugins
- Tracking down N+1 queries in Django: sentry-skills
- Training a classifier: scientific-agent-skills
- Writing a standalone script: trailofbits-skills

### wshobson/agents

To test your retry logic, ask your agent to use [python-testing-patterns](https://github.com/wshobson/agents/blob/main/plugins/python-development/skills/python-testing-patterns/SKILL.md) to mock a request that fails twice and then succeeds.

### Django AI Skills

Point [django-reviewer](https://github.com/vintasoftware/django-ai-plugins/blob/main/skills/django-reviewer/SKILL.md) at your new Django view to check if it follows the project's conventions.

### Sentry Skills

If a page runs 101 queries to list 100 users, use [django-perf-review](https://github.com/getsentry/skills/blob/main/skills/django-perf-review/SKILL.md) to trace the extra queries from the view to the template.

### Scientific Agent Skills

If you scale features before training a classifier, use the [scikit-learn](https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/scikit-learn/SKILL.md) skill to put both steps in the same pipeline.

### Trail of Bits Skills Marketplace

For a standalone Python script, use [modern-python](https://github.com/trailofbits/skills/blob/main/plugins/modern-python/skills/modern-python/SKILL.md) to declare dependencies inline with PEP 723.
