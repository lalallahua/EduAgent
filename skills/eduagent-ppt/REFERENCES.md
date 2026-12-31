# 设计参考

- [Anthropic PPTX](https://github.com/anthropics/skills/tree/main/skills/pptx) 提供视觉层次与可编辑交付的思路。
- [Frontend Slides](https://github.com/zarazhangrui/frontend-slides) 提供固定画布与密度控制的思路。
- [Academic PPT](https://github.com/zhangmw123/academic-ppt-skill) 提供论文证据和样稿的思路。
- [EvoSkills](https://github.com/EvoScientist/EvoSkills/tree/main/skills/academic-slides) 提供听众与学术叙事的思路。
以上是设计参考，运行时仅加载本项目的教学规范。

[PPT Master](https://github.com/hugohe3/ppt-master/blob/main/skills/ppt-master/SKILL.md) 的设计约束和原生数据对象启发了本项目的白底版式、可编辑矩阵、带工作簿的图表及共用讲稿。这里由布局函数产生课堂元素，导出层按其语义生成 Office 对象，不加载上游脚本、安装流程或整套模板。
