// 全量测试并行时 Windows 上偶发渲染排队：放宽 Testing Library 的异步查找等待。
import { configure } from "@testing-library/dom";

configure({ asyncUtilTimeout: 5000 });
