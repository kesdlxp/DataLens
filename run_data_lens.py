"""打包与直接运行的入口脚本：python run_data_lens.py [数据文件]"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.main import main

if __name__ == "__main__":
    raise SystemExit(main())
