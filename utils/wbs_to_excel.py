import os
import json
import pandas as pd
from pathlib import Path

os.environ["NUMEXPR_MAX_THREADS"] = "16"  # 设置NumExpr使用16核

def jsonl_to_excel(jsonl_file: str, excel_file: str):
    """将 JSONL 文件转换为 Excel 文件
    
    Args:
        jsonl_file: JSONL 文件路径
        excel_file: 输出的 Excel 文件路径
    """
    # 读取 JSONL 文件
    data = []
    with open(jsonl_file, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                data.append(json.loads(line))
    
    # 转换为 DataFrame
    df = pd.DataFrame(data)
    
    # 重新排列列顺序
    columns = [
        'level',
        'text',
        'size',
        'background_color',
        'text_color',
        'font',
        'is_bold',
        'has_line',
        'has_arrow',
        'arrow_direction'
    ]
    
    # 确保所有列都存在，不存在的用 None 填充
    for col in columns:
        if col not in df.columns:
            df[col] = None
    
    # 选择并排序列
    df = df[columns]
    
    # 保存为 Excel 文件
    df.to_excel(excel_file, index=False, sheet_name='WBS数据')

def main():
    # 获取当前目录下的所有 JSONL 文件
    data_dir = Path('data/wbs')
    for jsonl_file in data_dir.glob('*.jsonl'):
        # 创建对应的 Excel 文件名
        excel_file = data_dir / f'{jsonl_file.stem}.xlsx'
        print(f'Converting {jsonl_file} to {excel_file}')
        jsonl_to_excel(str(jsonl_file), str(excel_file))

if __name__ == '__main__':
    main() 