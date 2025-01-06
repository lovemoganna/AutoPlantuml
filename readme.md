# PlantUML Diagram Generator

<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
        .metallic-title {
            background: linear-gradient(
                135deg,
                #c5c5c5 0%,
                #ffffff 50%,
                #c5c5c5 100%
            );
            padding: 15px 25px;
            border-radius: 10px;
            color: #333;
            font-weight: bold;
            display: inline-block;
            position: relative;
            box-shadow: 
                inset 0 0 20px rgba(0,0,0,0.2),
                0 5px 15px rgba(0,0,0,0.3);
            margin: 10px 0;
        }
        .metallic-title::before {
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: linear-gradient(
                45deg,
                transparent 0%,
                rgba(255,255,255,0.4) 45%,
                rgba(255,255,255,0.7) 50%,
                rgba(255,255,255,0.4) 55%,
                transparent 100%
            );
            animation: metallic 3s infinite linear;
            background-size: 200% 200%;
        }
        @keyframes metallic {
            0% { background-position: -100% -100%; }
            100% { background-position: 200% 200%; }
        }
    </style>
</head>
<body>
    <div class="metallic-title">由 AI Coding 强力驱动，为特征工程而生。</div>
</body>
</html>
<br>

## 内容简介

一个强大的 PlantUML 图表生成工具，支持多种图表类型，包括思维导图、WBS、序列图和活动图等。本工具采用数据与展示分离的设计理念，使用 JSONL 格式存储图表数据，便于维护和扩展。

## 功能特点

- 支持多种图表类型:
  - 思维导图 (Mind Map)：支持多层级、样式自定义
  - WBS (Work Breakdown Structure)：工作分解结构图
  - 序列图 (Sequence Diagram)：对象交互时序图
  - 活动图 (Activity Diagram)：流程活动图
  - JSON图表 (JSON Diagram)：JSON数据可视化
- 数据格式：
  - 使用 JSONL 格式存储图表数据
  - 支持数据与样式分离
  - 便于版本控制和团队协作
- 样式支持：
  - 自定义节点样式（颜色、大小、字体等）
  - 支持模板复用
  - 统一的样式管理
- 高级特性：
  - 异步批量处理
  - 自动布局优化
  - 错误处理和日志记录
  - 支持数据导出 (JSON/Excel)

## 项目结构

```markdown
project/
├── data/                    # 数据文件目录
│   ├── mindmap/            # 思维导图数据
│   ├── wbs/                # WBS 图表数据
│   ├── sequences/          # 序列图数据
│   └── activity/           # 活动图数据
│   └── json/                # JSON 图表数据
├── templates/              # 模板文件目录
│   └── style.puml         # 通用样式模板
├── utils/                  # 工具类目录
│   ├── mindmap_generator.py    # 思维导图生成器
│   ├── wbs_generator.py        # WBS图生成器
│   ├── sequence_generator.py   # 序列图生成器
│   ├── activity_generator.py   # 活动图生成器
│   └── logger.py              # 日志管理
│   └── puml_to_jsonl.py       # PUML 转换为 JSONL
│   └── yaml_to_json.py        # YAML 转换为 JSON
│   └── json_renderer.py       # JSON 渲染器
├── output/                # 输出目录
├── config/               # 配置文件目录
│   └── settings.py      # 全局配置
└── main.py              # 主程序入口
```

## 使用方法

### 1. 数据篡改

重点在于修改 data 目录下的 puml 文件，修改 puml 文件中的内容，需要符合 PlantUML 的语法，建议利用少样本学习，快速生成符合要求的 puml 文件。



### 2. 命令行使用

生成所有类型的图表：
```makefile
make all
```

仅生成特定类型的图表：
```makefile
make mindmap                # 生成思维导图
make wbs                    # 生成WBS图
make sequences              # 生成序列图
make activity               # 生成活动图
make json                   # 生成JSON图
```

### 3. 样式定制

在 `templates/style.puml` 中定义全局样式：
```puml
<style>
mindmapDiagram {
  node {
    BackgroundColor white
    FontColor black
    FontSize 14
  }
  arrow {
    LineColor black
  }
}
</style>
```

### 4. 效果预览

#### 4.1 活动图

![简单](./output/all/activity_activity.svg)

![复杂](./output/all/activity2_activity.svg)

#### 4.2 思维导图

![简单](./output/all/mindmap2_mindmap.svg)

![复杂](./output/all/mindmap_mindmap.svg)

#### 4.3 序列图

![简单](./output/all/sequence_sequences.svg)

![复杂1](./output/all/sequence2_sequences.svg)

![复杂2](./output/all/sequence3_sequences.svg)

#### 4.4 WBS 工作分解图

![简单](./output/all/wbs_source_data2_wbs.svg)

![复杂](./output/all/wbs_source_data_wbs.svg)

#### 4.5 JSON 图表

![简单](./output/all/json_complex.svg)

![复杂](./output/all/json_simple.svg)

## 环境要求

- Python 3.8+
- Java Runtime Environment (JRE)
- PlantUML.jar

## 安装步骤

1. 克隆仓库：
```bash
git clone <repository_url>
```

2. 安装依赖：
```bash
pip install -r requirements.txt
```

3. 确保已安装 JRE 并配置 JAVA_HOME

## 注意事项

1. 确保数据文件使用 UTF-8 编码
2. 图表生成前会自动创建输出目录
3. 支持 SVG 格式输出
4. 建议定期备份数据文件

## 常见问题

1. 如果出现编码问题，请检查文件编码是否为 UTF-8
2. 如果图表无法生成，请检查 Java 环境和 PlantUML.jar 是否正确配置
3. 如果样式不生效，请检查样式文件路径是否正确

## 贡献指南

欢迎提交 Issue 和 Pull Request 来帮助改进项目。在提交代码前，请确保：

1. 代码符合项目的编码规范
2. 添加了必要的测试用例
3. 更新了相关文档

## 许可证

MIT License