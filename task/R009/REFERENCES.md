# 本机复用顺序与上游资料

1. [HeuristicDoc #13](https://github.com/AIwork4me/HeuristicDoc/pull/13) 返修版及固定的 R006/R007 证据。执行时先核实脚本、模型和分组身份。不得只参考最新网页数字。
2. [PaddleOCR-VL-ROCm](https://github.com/AIwork4me/PaddleOCR-VL-ROCm) 复用本机真实 1.8、事件和组装。只读原仓，薄适配在 HeuristicDoc 编写。旧代码与当前版本有差异时保存对应提交。
3. [PP-OCRv5_mobile_rec 官方模型卡](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_rec) 标为中英文行识别。使用独立的 [Text Recognition 模块](https://www.paddleocr.ai/latest/en/version3.x/module_usage/text_recognition.html)。文档列出的模型文件规模约 16 MB。选择它是为了让 CPU 行级部署、切行与拒绝可以分开验证。上游测试耗时、精度不能当作本机指标。
4. [ONNX Runtime 执行提供程序](https://onnxruntime.ai/docs/execution-providers/) 供已验证的同权重 CPU 适配。优先已有本机模型。缺失时只从官方模型卡或文档的推理权重入口下载到独立缓存，记录版本、来源、许可、字节数、摘要和模型身份，固定离线目录。先隔离依赖，不动已有 0.9B 环境。禁止为兼容性下载无来源的转换版本。后续全部预测禁网。
5. [OmniDocBench 标注结构和官方评测](https://github.com/opendatalab/OmniDocBench) 提供布局块、多边形、文本、合并和跨段关系。以本地冻结版实际字段为准。页面 block 与 C5 裁图无法先验一一对应。
6. [OmniDocBench-ROCm](https://github.com/AIwork4me/OmniDocBench-ROCm) 只复用原评分链。固定 R006 实际上游版本、输入和指标，不拉新榜单或改原评分器。研究数据遵循现有许可，禁公开样本。

关于翁家翌的启发式学习，本轮沿用用户提供的第 8 条思路，记录首次迁移表现、真实反馈引起的代码修改和合成到真实的差距。同时加入原正确项回归率。本项目使用现成识别网络，属于规则与小专模混合实验，不宣称满足无神经网络挑战。
