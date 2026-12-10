import { configure } from "@testing-library/react";

// Several builders run their checks on one Mac at once; a screen that needs two or three answers
// can then take more than the default 1 s to appear. A missing element still fails, after 3 s.
configure({ asyncUtilTimeout: 3000 });
