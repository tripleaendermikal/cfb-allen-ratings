"""Charts hub route and payload."""

import unittest

from app import create_app
from cfb_rating.viz_hub import build_viz_payload


class VizHubTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = self.app.test_client()

    def test_charts_route_ok(self):
        resp = self.client.get("/charts")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn("Interactive Charts", body)
        self.assertIn("__VIZ__", body)
        self.assertIn("viz-hub.js", body)

    def test_charts_view_query(self):
        resp = self.client.get("/charts?view=scatter&week=1")
        self.assertEqual(resp.status_code, 200)
        self.assertIn('value="scatter"', resp.get_data(as_text=True))

    def test_payload_sections(self):
        with self.app.app_context():
            from app import DATA_DIR
            from app import DataStore

            store = DataStore(DATA_DIR)
            week = store.ranking_weeks[-1] if store.ranking_weeks else 1
            payload = build_viz_payload(store, week)
        for key in (
            "timeline",
            "odds_timeline",
            "cutline",
            "movers",
            "resume_scatter",
        ):
            self.assertIn(key, payload)

    def test_new_chart_views(self):
        for view in ("odds_timeline", "cutline", "movers"):
            resp = self.client.get(f"/charts?view={view}")
            self.assertEqual(resp.status_code, 200)
            self.assertIn(f'value="{view}"', resp.get_data(as_text=True))

    def test_removed_views_fallback_to_timeline(self):
        for view in ("blend", "equity", "wins", "playoff_worthiness"):
            resp = self.client.get(f"/charts?view={view}")
            self.assertEqual(resp.status_code, 200)
            self.assertIn('value="timeline"', resp.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()