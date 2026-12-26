from rest_framework.response import Response


def ok(data=None, message='OK'):
    """成功响应：{"code": 0, "data": ..., "message": "OK"}"""
    return Response({'code': 0, 'data': data, 'message': message})


def fail(message='Operation failed.', code=1):
    """业务失败响应（HTTP 200，前端直接展示 message）"""
    return Response({'code': code, 'data': None, 'message': message})
