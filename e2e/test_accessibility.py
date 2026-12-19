from pathlib import Path

AXE = Path(__file__).parent / "node_modules" / "axe-core" / "axe.min.js"


def test_dashboard_accessibility(page):
    page.add_script_tag(path=str(AXE))
    violations = page.evaluate("""async () => {
      const result = await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']}});
      return result.violations.map(v => ({id: v.id, impact: v.impact, targets: v.nodes.map(n => n.target)}));
    }""")
    assert not violations, violations
