# -*- coding: utf-8 -*-
"""统一的路径处理

区别两个目录：
  app_dir()  放「用户数据」：配置、key、日志、记忆
             源码运行时 = 脚本目录；打包后 = exe 所在目录
  res_dir()  放「只读资源」：图标、知识库、模型
             源码运行时 = 脚本目录；打包后 = 解压出的临时目录 (_MEIPASS)

不做这个区分，打包后会出现两种事故：
  1. API key 存在临时目录里，一关程序就没了
  2. 图标/模型找不到，静默失效
"""
import os
import sys


def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def res_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", app_dir())
    return os.path.dirname(os.path.abspath(__file__))


def user_file(name: str) -> str:
    """用户数据文件（可写、要持久）"""
    return os.path.join(app_dir(), name)


def res_file(*parts) -> str:
    """只读资源文件"""
    return os.path.join(res_dir(), *parts)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))
