"""
域名生成器 - 使用base-26编码实现cursor机制

核心原理：
- 将字母a-z映射为数字0-25（base-26）
- cursor是一个整数，表示当前可变部分的索引
- 通过cursor可以计算出当前的域名组合
- 支持前缀、后缀、固定长度约束

示例：
- length=4, prefix="", suffix="" => 可变部分长度=4
  cursor=0 => aaaa.com
  cursor=1 => aaab.com
  cursor=26*26*26 => baaa.com

- length=4, prefix="ab", suffix="" => 可变部分长度=2
  cursor=0 => abaa.com
  cursor=1 => abab.com
  cursor=26 => abba.com
"""
import re
from typing import List, Tuple, Optional, Iterator
from dataclasses import dataclass


@dataclass
class DomainPattern:
    """域名模式配置"""
    length: int
    prefix: str = ""
    suffix: str = ""
    tlds: List[str] = None

    def __post_init__(self):
        if self.tlds is None:
            self.tlds = ["com"]
        # 验证输入
        if not re.match(r'^[a-z]*$', self.prefix):
            raise ValueError("前缀只能包含小写字母a-z")
        if not re.match(r'^[a-z]*$', self.suffix):
            raise ValueError("后缀只能包含小写字母a-z")
        if self.length < 1:
            raise ValueError("长度必须大于0")
        if len(self.prefix) + len(self.suffix) > self.length:
            raise ValueError("前缀+后缀长度不能超过总长度")

    @property
    def variable_length(self) -> int:
        """可变部分长度"""
        return self.length - len(self.prefix) - len(self.suffix)

    @property
    def total_combinations(self) -> int:
        """总组合数"""
        return 26 ** self.variable_length

    @property
    def total_domains(self) -> int:
        """总域名数（组合数 * TLD数量）"""
        return self.total_combinations * len(self.tlds)


class DomainGenerator:
    """域名生成器 - 使用迭代器模式，避免一次性生成所有域名"""

    def __init__(self, pattern: DomainPattern):
        self.pattern = pattern
        self._current_cursor = 0

    @staticmethod
    def encode_cursor(cursor: int) -> str:
        """将cursor编码为字符串（用于存储）"""
        return str(cursor)

    @staticmethod
    def decode_cursor(cursor_str: str) -> int:
        """将字符串解码为cursor"""
        return int(cursor_str)

    def cursor_to_string(self, cursor: int) -> str:
        """
        将cursor转换为可变部分的字符串

        例如：variable_length=3
        cursor=0 => 'aaa'
        cursor=1 => 'aab'
        cursor=26 => 'aba'
        cursor=26*26 => 'baa'
        """
        if cursor >= self.pattern.total_combinations:
            raise ValueError(f"cursor {cursor} 超出范围")

        result = []
        remaining = cursor

        for _ in range(self.pattern.variable_length):
            remaining, remainder = divmod(remaining, 26)
            result.append(chr(ord('a') + remainder))

        # 反转结果（因为我们是从低位开始计算的）
        return ''.join(reversed(result))

    def string_to_cursor(self, string: str) -> int:
        """
        将字符串转换为cursor

        与cursor_to_string互为逆操作
        """
        if len(string) != self.pattern.variable_length:
            raise ValueError(f"字符串长度必须为 {self.pattern.variable_length}")

        cursor = 0
        for i, char in enumerate(string):
            if char < 'a' or char > 'z':
                raise ValueError("只能包含小写字母a-z")
            power = self.pattern.variable_length - 1 - i
            cursor += (ord(char) - ord('a')) * (26 ** power)

        return cursor

    def generate_from_cursor(self, cursor: int) -> List[str]:
        """
        根据cursor生成所有TLD的域名列表

        返回：[prefix + variable + suffix + tld for tld in tlds]
        """
        variable = self.cursor_to_string(cursor)
        domain_base = self.pattern.prefix + variable + self.pattern.suffix
        return [f"{domain_base}.{tld}" for tld in self.pattern.tlds]

    def iterator(self, start_cursor: int = 0, max_count: Optional[int] = None) -> Iterator[Tuple[int, List[str]]]:
        """
        域名迭代器

        Args:
            start_cursor: 起始cursor
            max_count: 最大生成数量（None表示无限制）

        Yields:
            (cursor, [domain1, domain2, ...])
        """
        cursor = start_cursor
        count = 0

        while cursor < self.pattern.total_combinations:
            if max_count is not None and count >= max_count:
                break

            yield cursor, self.generate_from_cursor(cursor)
            cursor += 1
            count += 1

    def set_cursor(self, cursor: int):
        """设置当前cursor（用于断点续扫）"""
        if cursor < 0 or cursor > self.pattern.total_combinations:
            raise ValueError(f"cursor {cursor} 超出范围")
        self._current_cursor = cursor

    def get_progress(self, cursor: int) -> Tuple[int, int]:
        """获取进度信息"""
        return cursor, self.pattern.total_combinations


def validate_domain_pattern(length: int, prefix: str, suffix: str, tlds: List[str]) -> DomainPattern:
    """验证并创建域名模式"""
    # 验证TLD
    valid_tlds = []
    for tld in tlds:
        tld = tld.lower().strip()
        if not re.match(r'^[a-z]+$', tld):
            raise ValueError(f"TLD '{tld}' 格式无效")
        valid_tlds.append(tld)

    if not valid_tlds:
        raise ValueError("至少需要一个有效的TLD")

    return DomainPattern(
        length=length,
        prefix=prefix.lower(),
        suffix=suffix.lower(),
        tlds=valid_tlds
    )


def compute_total_target(pattern: DomainPattern, start_cursor: int = 0,
                         max_to_scan: Optional[int] = None, scanned_count: int = 0) -> int:
    """计算任务总目标域名数"""
    remaining = max(pattern.total_combinations - start_cursor, 0) * len(pattern.tlds)
    if max_to_scan is not None:
        remaining = min(max_to_scan, remaining)
    if scanned_count:
        remaining = max(remaining, scanned_count)
    return remaining


# 示例用法和测试
if __name__ == "__main__":
    # 测试1: 固定长度4，无前后缀
    print("测试1: 固定长度4，无前后缀")
    pattern = DomainPattern(length=4, prefix="", suffix="", tlds=["com"])
    gen = DomainGenerator(pattern)
    for cursor, domains in gen.iterator(max_count=5):
        print(f"cursor={cursor}: {domains}")

    print(f"\n总组合数: {pattern.total_combinations}")
    print(f"cursor 0: {gen.cursor_to_string(0)}")
    print(f"cursor 26: {gen.cursor_to_string(26)}")
    print(f"cursor 26*26: {gen.cursor_to_string(26*26)}")

    # 测试2: 前缀ab，长度4
    print("\n测试2: 前缀ab，长度4")
    pattern = DomainPattern(length=4, prefix="ab", suffix="", tlds=["com", "cn"])
    gen = DomainGenerator(pattern)
    for cursor, domains in gen.iterator(max_count=5):
        print(f"cursor={cursor}: {domains}")

    # 测试3: 后缀xy，长度4
    print("\n测试3: 后缀xy，长度4")
    pattern = DomainPattern(length=4, prefix="", suffix="xy", tlds=["com"])
    gen = DomainGenerator(pattern)
    for cursor, domains in gen.iterator(max_count=5):
        print(f"cursor={cursor}: {domains}")

    # 测试4: 前缀ab，后缀xy，长度4（无可变部分）
    print("\n测试4: 前缀ab，后缀xy，长度4（无?）")
    pattern = DomainPattern(length=4, prefix="ab", suffix="xy", tlds=["com"])
    gen = DomainGenerator(pattern)
    for cursor, domains in gen.iterator(max_count=5):
        print(f"cursor={cursor}: {domains}")

    # 测试5: 断点续扫
    print("\n测试5: 断点续扫")
    pattern = DomainPattern(length=3, prefix="", suffix="", tlds=["com"])
    gen = DomainGenerator(pattern)
    
    # 扫描前5个
    print("第一批:")
    for cursor, domains in gen.iterator(max_count=5):
        print(f"cursor={cursor}: {domains}")
    
    # 从cursor=10继续
    print("\n第二批（从cursor=10开始）:")
    for cursor, domains in gen.iterator(start_cursor=10, max_count=5):
        print(f"cursor={cursor}: {domains}")
