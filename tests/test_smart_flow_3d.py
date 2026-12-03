import unittest

import smart_flow_3d as s3
import smart_flow_page as p2


class T(unittest.TestCase):
    def test_page_has_all_models_and_local_three(self):
        h = s3.HTML
        self.assertIn('/static/three.min.js', h)
        for k in ('mIdx', 'mSec', 'mCur', 'mMov', 'mRing', 'mBr', '/api/smart-flow', '/smart-flow-2d'):
            self.assertIn(k, h)

    def test_2d_page_still_there_and_hookable(self):
        self.assertIn("<body>", p2.HTML)

    def test_no_external_scripts(self):
        self.assertNotIn("http://", s3.HTML.replace("http://www.w3.org", ""))
        self.assertNotIn("https://", s3.HTML)


if __name__ == "__main__":
    unittest.main()
