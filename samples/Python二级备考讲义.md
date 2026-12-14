# Python 二级（全国计算机等级考试）备考讲义

> 本讲义用于知识库检索测试。内容覆盖考试结构、公共基础知识、Python 语法核心点与常见题型。

## 一、考试结构

全国计算机等级考试二级 Python 语言程序设计科目，上机考试，时长 120 分钟，满分 100 分。

题型分两类：

- 选择题 40 题，每题 1 分，共 40 分，其中包含 10 分的公共基础知识。
- 操作题 3 题，共 60 分：第一题为基本编程题，第二题为简单应用题，第三题为综合应用题。

操作题在指定目录下完成，结果要按题目要求保存到指定文件，通常是 `out.txt` 或 `data.csv`。改错题常见形式是给出带错误的源文件，要求修改后按原文件名保存。

## 二、公共基础知识

公共基础知识占 10 分，考点固定，性价比高。

### 2.1 数据结构

- 线性表：顺序存储用数组，链式存储用指针。
- 栈：后进先出（LIFO），只能在一端操作。
- 队列：先进先出（FIFO），在一端入队、另一端出队。
- 二叉树：每个结点最多两棵子树；前序遍历顺序为根、左、右，中序为左、根、右，后序为左、右、根。
- 完全二叉树：除最后一层外每层都满，且最后一层结点从左向右连续。
- 查找：顺序查找平均比较次数为 (n+1)/2，二分查找要求有序表，时间复杂度为 O(log₂n)。

### 2.2 算法复杂度

- 时间复杂度：基本操作重复执行的次数与问题规模 n 的关系。
- 空间复杂度：算法执行过程中所需的存储空间。
- 常见量级：O(1) < O(log n) < O(n) < O(n log n) < O(n²) < O(2ⁿ)。

### 2.3 软件工程与数据库

- 软件生命周期：可行性研究与计划、需求分析、概要设计、详细设计、编码、测试、维护。
- 测试方法：白盒测试看内部逻辑，路径覆盖；黑盒测试看输入输出，方法有等价类划分、边界值分析。
- 数据库：关系模型的三类完整性约束为实体完整性、参照完整性、用户定义完整性。
- E-R 图：矩形表示实体，椭圆表示属性，菱形表示联系。
- SQL 关键字：SELECT 查询、INSERT 插入、UPDATE 更新、DELETE 删除、WHERE 条件、GROUP BY 分组、ORDER BY 排序。

## 三、Python 基础语法

### 3.1 变量与命名

标识符由字母、数字、下划线组成，不能以数字开头，不能是关键字，区分大小写。常见关键字有 and、as、break、class、continue、def、elif、else、except、for、from、global、if、import、in、is、lambda、not、or、pass、raise、return、try、while、with、yield。

### 3.2 数据类型

- 整型 int：不限位数。
- 浮点型 float：注意浮点误差，0.1 + 0.2 的结果不等于 0.3。
- 复数 complex：形如 1+2j，用 real 和 imag 取实部虚部。
- 布尔型 bool：True 和 False，本质是 1 和 0。
- 字符串 str：不可变类型，用单引号、双引号或三引号表示。
- 列表 list：可变、有序、可重复。
- 元组 tuple：不可变、有序。
- 字典 dict：键值对，键必须不可变且唯一。
- 集合 set：无序、不重复，可做交并差运算。

类型转换函数：int()、float()、str()、list()、tuple()、set()、dict()。

### 3.3 运算符

- 算术：/ 总是得到浮点数，// 是整除，% 取余，** 幂运算。
- 比较：== 判断值相等，is 判断对象同一。
- 逻辑：and、or、not，具有短路特性。
- 优先级：幂运算 > 一元正负 > 乘除取余 > 加减 > 比较 > not > and > or。

### 3.4 字符串操作

```python
s = "Hello, World"
s.upper()          # 'HELLO, WORLD'
s.lower()          # 'hello, world'
s.split(", ")      # ['Hello', 'World']
s.replace("o", "0")  # 'Hell0, W0rld'
s.strip()          # 去掉两端空白
s.find("World")    # 7，找不到返回 -1
s.count("l")       # 3
",".join(["a", "b"])  # 'a,b'
s[::-1]            # 反转字符串
len(s)             # 12
```

字符串切片规则：s[i:j:k]，从 i 到 j（不含 j），步长 k；i、j 为空表示首尾，k 为负表示逆序。

### 3.5 列表操作

```python
nums = [3, 1, 2]
nums.append(4)       # 末尾追加
nums.insert(0, 9)    # 指定位置插入
nums.remove(1)       # 按值删除第一个匹配项
nums.pop()           # 弹出末尾元素
nums.sort()          # 升序原地排序
sorted(nums)         # 返回新列表
nums.reverse()       # 原地反转
len(nums)            # 长度
sum(nums)            # 求和
max(nums), min(nums) # 最值
```

列表推导式：[x*2 for x in range(5) if x % 2 == 0]，结果是 [0, 4, 8]。

### 3.6 字典操作

```python
d = {"a": 1, "b": 2}
d["c"] = 3           # 新增或修改
d.get("z", 0)        # 取值，不存在返回默认值
d.keys()             # 键视图
d.values()           # 值视图
d.items()            # 键值对视图
d.pop("a")           # 删除并返回值
"a" in d             # 判断键是否存在
```

### 3.7 集合运算

```python
s1 = {1, 2, 3}
s2 = {2, 3, 4}
s1 & s2   # {2, 3} 交集
s1 | s2   # {1, 2, 3, 4} 并集
s1 - s2   # {1} 差集
s1 ^ s2   # {1, 4} 对称差集
```

## 四、程序控制结构

### 4.1 条件分支

```python
score = 85
if score >= 90:
    grade = "优秀"
elif score >= 60:
    grade = "及格"
else:
    grade = "不及格"
```

条件表达式：grade = "及格" if score >= 60 else "不及格"。

### 4.2 循环

```python
# for 遍历序列
for i in range(1, 6):
    print(i)

# while 条件循环
n = 1
while n <= 5:
    print(n)
    n += 1
```

range() 用法：range(stop) 从 0 开始；range(start, stop)；range(start, stop, step)。range 对象不直接打印出元素，需转成列表。

循环控制：break 跳出整个循环，continue 跳过本次迭代，else 子句在循环没有被 break 打断时执行。

### 4.3 异常处理

```python
try:
    x = int(input("请输入数字："))
except ValueError:
    print("输入的不是数字")
except ZeroDivisionError as e:
    print("除零错误", e)
else:
    print("正常", x)
finally:
    print("程序结束")
```

常见异常：NameError、TypeError、ValueError、IndexError、KeyError、AttributeError、ZeroDivisionError、FileNotFoundError、SyntaxError。

## 五、函数与模块

### 5.1 定义与调用

```python
def area(r, pi=3.14):
    return pi * r * r

print(area(2))          # 使用默认参数
print(area(2, 3.14159)) # 位置传参
```

- 位置参数在前，关键字参数在后。
- 默认参数必须放在形参列表末尾，且默认值只在定义时求值一次。
- *args 收集多余位置参数为元组，**kwargs 收集多余关键字参数为字典。
- return 不写时函数返回 None。

### 5.2 作用域

局部变量只在函数内部可见，全局变量在函数内需要用 global 声明才能修改。变量查找顺序为局部 → 外层 → 全局 → 内置。

### 5.3 常用标准库

- math：math.pi、math.sqrt()、math.pow()、math.floor()、math.ceil()。
- random：random.random() 返回 0 到 1 的浮点数，random.randint(a, b) 含两端，random.choice(seq) 随机选一个，random.shuffle(lst) 原地打乱，random.seed() 固定种子。
- time：time.time() 时间戳，time.sleep() 暂停。
- os：os.path.exists()、os.listdir()、os.mkdir()。
- jieba：中文分词，jieba.lcut("文本") 返回词列表。
- wordcloud：词云绘制，配合 jieba 使用。

## 六、文件操作

### 6.1 打开模式

- 'r' 只读，默认模式，文件不存在报 FileNotFoundError。
- 'w' 写入，文件存在则清空，不存在则创建。
- 'a' 追加，文件不存在则创建。
- 'x' 独占创建，文件已存在则报错。
- 'b' 二进制模式，如 'rb'、'wb'。
- '+' 读写模式，如 'r+'。

### 6.2 读写示例

```python
# 写入
with open("out.txt", "w", encoding="utf-8") as f:
    f.write("第一行\n")
    f.writelines(["第二行\n", "第三行\n"])

# 读取
with open("out.txt", "r", encoding="utf-8") as f:
    text = f.read()        # 读全部
    # f.readline() 读一行
    # f.readlines() 读成列表

# 逐行处理并统计
count = 0
with open("out.txt", "r", encoding="utf-8") as f:
    for line in f:
        if line.strip():
            count += 1
```

with 语句会自动关闭文件，推荐优先使用。

### 6.3 CSV 文件

```python
import csv
with open("data.csv", "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["姓名", "成绩"])
    writer.writerow(["张三", 88])

with open("data.csv", "r", encoding="utf-8") as f:
    for row in csv.reader(f):
        print(row)
```

注意写 CSV 时要加 newline=""，否则 Windows 下会出现空行。

## 七、常见题型与解题套路

### 7.1 基础编程题

常见要求：统计数字位数、计算阶乘、判断素数、求水仙花数、字符串反转、大小写转换。

判断素数模板：

```python
def is_prime(n):
    if n < 2:
        return False
    for i in range(2, int(n ** 0.5) + 1):
        if n % i == 0:
            return False
    return True
```

### 7.2 简单应用题

常见要求：文本词频统计、数据清洗后写入文件、字典排序输出。

词频统计模板：

```python
import jieba
freq = {}
with open("article.txt", "r", encoding="utf-8") as f:
    for word in jieba.lcut(f.read()):
        if len(word) >= 2:
            freq[word] = freq.get(word, 0) + 1

# 按次数降序、词升序输出前 10
items = sorted(freq.items(), key=lambda x: (-x[1], x[0]))[:10]
with open("out.txt", "w", encoding="utf-8") as f:
    for word, cnt in items:
        f.write(f"{word}:{cnt}\n")
```

### 7.3 综合应用题

常见要求：读取数据文件做统计、按条件筛选并格式化输出、绘制图表。

绘图常用 turtle：

```python
import turtle
turtle.pensize(3)
turtle.color("red")
for i in range(4):
    turtle.forward(100)
    turtle.right(90)
turtle.done()
```

## 八、易错点清单

- 中文标点混入代码导致 SyntaxError。
- 缩进不一致：Python 用缩进表示代码块，Tab 与空格混用会报错。
- 用 == 比较字符串时忽略大小写差异，应先统一 lower()。
- range(1, 5) 只到 4，不含 5。
- 列表的 sort() 返回 None，不要写成 nums = nums.sort()。
- 字符串不可变，s.replace() 返回新串，原串不变。
- 字典的键必须是不可变类型，不能用列表作键。
- 文件写入后未关闭导致内容未落盘，用 with 避免。
- 浮点数比较不要用 ==，改用 abs(a - b) < 1e-9。
- input() 返回字符串，参与计算前要 int() 转换。

## 九、复习节奏建议

1. 第一周：数据类型、运算符、字符串与列表操作，配合上机练习。
2. 第二周：控制结构、函数、异常处理与文件操作。
3. 第三周：公共基础知识背诵，配合选择题专项。
4. 第四周：整套模拟题限时训练，重点练习操作题的文件输出格式。
