import json
from typing import Any

from eth_account import Account
from web3 import Web3
from web3.types import TxParams

from src.tools import ToolDefinition

ROUTER_ABI: list[dict[str, Any]] = [
    {
        "inputs": [
            {"internalType": "uint256", "name": "amountOutMin", "type": "uint256"},
            {"internalType": "address[]", "name": "path", "type": "address[]"},
            {"internalType": "address", "name": "to", "type": "address"},
            {"internalType": "uint256", "name": "deadline", "type": "uint256"},
        ],
        "name": "swapExactETHForTokensSupportingFeeOnTransferTokens",
        "outputs": [],
        "stateMutability": "payable",
        "type": "function",
    },
    {
        "inputs": [
            {"internalType": "uint256", "name": "amountOutMin", "type": "uint256"},
            {"internalType": "address[]", "name": "path", "type": "address[]"},
            {"internalType": "address", "name": "to", "type": "address"},
            {"internalType": "uint256", "name": "deadline", "type": "uint256"},
        ],
        "name": "swapExactETHForTokens",
        "outputs": [{"internalType": "uint256[]", "name": "amounts", "type": "uint256[]"}],
        "stateMutability": "payable",
        "type": "function",
    },
    {
        "inputs": [
            {"internalType": "uint256", "name": "amountIn", "type": "uint256"},
            {"internalType": "uint256", "name": "amountOutMin", "type": "uint256"},
            {"internalType": "address[]", "name": "path", "type": "address[]"},
            {"internalType": "address", "name": "to", "type": "address"},
            {"internalType": "uint256", "name": "deadline", "type": "uint256"},
        ],
        "name": "swapExactTokensForETHSupportingFeeOnTransferTokens",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    },
]
_INT_TYPES = {
    "uint", "int",
    "uint8", "uint16", "uint32", "uint64", "uint128", "uint256",
    "int8", "int16", "int32", "int64", "int128", "int256",
}

def _get_web3(rpc_node: str) -> Web3:
    return Web3(Web3.HTTPProvider(rpc_node))

class GetReceiptTool(ToolDefinition):
    name = "get_receipt"
    description = "根据交易哈希获取交易收据（receipt），包含状态、gas消耗、日志等信息。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "tx_hash": {
                    "type": "string",
                    "description": "交易哈希，如 0xabc123...",
                },
                "rpc_node": {
                    "type": "string",
                    "description": "RPC节点url",
                },
            },
            "required": ["tx_hash", "rpc_node"],
        }

    def execute(self, *, rpc_node: str, tx_hash: str, **_kwargs: Any) -> Any:
        w3 = _get_web3(rpc_node)
        receipt = w3.eth.get_transaction_receipt(tx_hash)
        if receipt is None:
            return {"error": f"未找到交易收据: {tx_hash}"}
        return {
            "transactionHash": receipt["transactionHash"].hex(),
            "blockNumber": receipt["blockNumber"],
            "gasUsed": receipt["gasUsed"],
            "status": receipt["status"],
            "from": receipt["from"],
            "to": receipt["to"],
            "contractAddress": receipt.get("contractAddress"),
            "logs": [
                {
                    "address": log["address"],
                    "topics": [t.hex() for t in log["topics"]],
                    "data": log["data"],
                }
                for log in receipt["logs"]
            ],
        }

class GetTransactionTool(ToolDefinition):
    name = "get_transaction"
    description = "根据交易哈希获取交易详情，包含发送者、接收者、金额、gas等信息。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "tx_hash": {
                    "type": "string",
                    "description": "交易哈希，如 0xabc123...",
                },
                "rpc_node": {
                    "type": "string",
                    "description": "RPC节点url",
                },
            },
            "required": ["tx_hash", "rpc_node"],
        }

    def execute(self, *, rpc_node: str, tx_hash: str, **_kwargs: Any) -> Any:
        w3 = _get_web3(rpc_node)
        tx = w3.eth.get_transaction(tx_hash)
        if tx is None:
            return {"error": f"未找到交易: {tx_hash}"}
        return {
            "hash": tx["hash"].hex(),
            "blockNumber": tx["blockNumber"],
            "from": tx["from"],
            "to": tx["to"],
            "value": tx["value"],
            "gas": tx["gas"],
            "gasPrice": tx["gasPrice"],
            "input": tx["input"].hex() if tx["input"] else "0x",
            "nonce": tx["nonce"],
        }

class InvokeContractTool(ToolDefinition):
    name = "invoke_contract"
    description = "通过合约ABI调用合约方法。支持只读方法（call）和写入方法（send）。call 不消耗 gas，send 会发送交易并消耗 gas。send 类型必须提供 private_key。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "contract_address": {
                    "type": "string",
                    "description": "合约地址，如 0x1234...",
                },
                "abi": {
                    "type": "string",
                    "description": "合约的 ABI JSON 字符串，可以是完整 ABI 数组，也可以只包含所需方法的 ABI 项",
                },
                "method_name": {
                    "type": "string",
                    "description": "要调用的合约方法名，如 'balanceOf'、'transfer' 等",
                },
                "method_type": {
                    "type": "string",
                    "enum": ["call", "send"],
                    "description": "调用类型：'call' 为只读调用（view/pure 方法），'send' 为写入调用（会发送交易，消耗 gas）",
                },
                "args": {
                    "type": "array",
                    "description": "方法参数列表，按 ABI 顺序传入。如 ['0xAddress', 100]",
                },
                "value_eth": {
                    "type": "string",
                    "description": "随交易发送的 ETH 金额（仅 send 类型有效），默认 '0'",
                },
                "private_key": {
                    "type": "string",
                    "description": "发送方私钥，用于签名交易（仅 send 类型必填），如 0xabc123...",
                },
                "rpc_node": {
                    "type": "string",
                    "description": "RPC节点url",
                },
            },
            "required": ["contract_address", "abi", "method_name", "method_type", "rpc_node"],
        }

    def execute(
            self,
            *,
            rpc_node: str,
            contract_address: str,
            abi: str,
            method_name: str,
            method_type: str,
            args: list[Any] | None = None,
            value_eth: str = "0",
            private_key: str = "",
            **_kwargs: Any,
    ) -> Any:
        w3 = _get_web3(rpc_node)
        if args is None:
            args = []

        try:
            abi_list = json.loads(abi)
        except json.JSONDecodeError as e:
            return {"error": f"ABI JSON 解析失败: {e}"}

        contract = w3.eth.contract(
            address=Web3.to_checksum_address(contract_address),
            abi=abi_list,
        )

        if not hasattr(contract.functions, method_name):
            available = [fn for fn in dir(contract.functions) if not fn.startswith("_")]
            return {"error": f"合约中未找到方法 '{method_name}'，可用方法: {available}"}

        for abi_item in abi_list:
            if abi_item.get("name") == method_name and abi_item.get("type") == "function":
                inputs = abi_item.get("inputs", [])
                for i, inp in enumerate(inputs):
                    if i < len(args) and inp.get("type") in _INT_TYPES:
                        if isinstance(args[i], str):
                            try:
                                args[i] = int(args[i], 0) if args[i].startswith("0x") else int(args[i])
                            except (ValueError, TypeError):
                                pass
                break

        contract_method = getattr(contract.functions, method_name)

        if method_type == "call":
            try:
                result = contract_method(*args).call()
            except Exception as e:
                return {"error": f"call 调用失败: {e}"}

            if isinstance(result, bytes):
                result = result.hex()
            elif isinstance(result, (list, tuple)):
                result = [
                    item.hex() if isinstance(item, bytes) else str(item)
                    for item in result
                ]
            elif not isinstance(result, (str, int, float, bool, type(None))):
                result = str(result)

            return {
                "methodType": "call",
                "contractAddress": contract_address,
                "method": method_name,
                "args": args,
                "result": result,
            }

        elif method_type == "send":
            if not private_key:
                return {"error": "send 调用必须提供 private_key 参数"}

            try:
                account = Account.from_key(private_key)
            except Exception as e:
                return {"error": f"私钥无效: {e}"}

            try:
                value_wei = Web3.to_wei(float(value_eth), "ether")
            except (ValueError, TypeError):
                value_wei = 0

            try:
                nonce = w3.eth.get_transaction_count(account.address)
                tx = {
                    "from": account.address,
                    "nonce": nonce,
                    "gasPrice": w3.eth.gas_price,
                    "chainId": w3.eth.chain_id,
                    "value": value_wei,
                }
                estimated_gas = contract_method(*args).estimate_gas(tx)
                tx["gas"] = int(estimated_gas * 1.2)
                tx_build = contract_method(*args).build_transaction(tx)
                signed = account.sign_transaction(tx_build)
                tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
            except Exception as e:
                return {"error": f"send 调用失败: {e}"}

            return {
                "methodType": "send",
                "contractAddress": contract_address,
                "method": method_name,
                "args": args,
                "transactionHash": tx_hash.hex(),
                "from": account.address,
                "valueEther": value_eth,
            }

        else:
            return {"error": f"无效的 method_type: '{method_type}'，请使用 'call' 或 'send'"}

class GetCodeTool(ToolDefinition):
    name = "get_code"
    description = "获取地址上的合约字节码，可用于判断某地址是否为合约。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "address": {
                    "type": "string",
                    "description": "以太坊地址",
                },
                "rpc_node": {
                    "type": "string",
                    "description": "RPC节点url",
                },
            },
            "required": ["address", "rpc_node"],
        }

    def execute(self, *, rpc_node: str, address: str, **_kwargs: Any) -> Any:
        w3 = _get_web3(rpc_node)
        code = w3.eth.get_code(address)
        return {
            "address": address,
            "isContract": code != b"" and code != b"\x00",
            "bytecodeSize": len(code),
            "bytecode": code.hex()[:200] + ("..." if len(code.hex()) > 200 else ""),
        }

class GetChainIdTool(ToolDefinition):
    name = "get_chain_id"
    description = "获取当前连接的链ID和连接状态。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "rpc_node": {
                    "type": "string",
                    "description": "RPC节点url",
                },
            },
            "required": ["rpc_node"],
        }

    def execute(self, *, rpc_node: str, **_kwargs: Any) -> Any:
        w3 = _get_web3(rpc_node)
        return {
            "chainId": w3.eth.chain_id,
            "isConnected": w3.is_connected(),
        }


class GetGasPriceTool(ToolDefinition):
    name = "get_gas_price"
    description = "获取当前网络的gas价格。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "rpc_node": {
                    "type": "string",
                    "description": "RPC节点url",
                },
            },
            "required": ["rpc_node"],
        }

    def execute(self, *, rpc_node: str, **_kwargs: Any) -> Any:
        w3 = _get_web3(rpc_node)
        gas_price = w3.eth.gas_price
        return {
            "gasPriceWei": str(gas_price),
            "gasPriceGwei": str(Web3.from_wei(gas_price, "gwei")),
        }


class GetNonceTool(ToolDefinition):
    name = "get_nonce"
    description = "查询地址的交易计数（nonce）。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "address": {
                    "type": "string",
                    "description": "以太坊地址",
                },
                "rpc_node": {
                    "type": "string",
                    "description": "RPC节点url",
                },
            },
            "required": ["address", "rpc_node"],
        }

    def execute(self, *, rpc_node: str, address: str, **_kwargs: Any) -> Any:
        w3 = _get_web3(rpc_node)
        nonce = w3.eth.get_transaction_count(address)
        return {"address": address, "nonce": nonce}

class GetBalanceTool(ToolDefinition):
    name = "get_balance"
    description = "查询地址的ETH余额。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "address": {
                    "type": "string",
                    "description": "以太坊地址，如 0x1234...",
                },
                "rpc_node": {
                    "type": "string",
                    "description": "RPC节点url",
                },
            },
            "required": ["address", "rpc_node"],
        }

    def execute(self, *, rpc_node: str, address: str, **_kwargs: Any) -> Any:
        w3 = _get_web3(rpc_node)
        balance_wei = w3.eth.get_balance(address)
        balance_eth = Web3.from_wei(balance_wei, "ether")
        return {
            "address": address,
            "balanceWei": str(balance_wei),
            "balanceEther": str(balance_eth),
        }


class GetBlockTool(ToolDefinition):
    name = "get_block"
    description = "根据区块号或标签（如 'latest'）获取区块信息。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "block": {
                    "type": "string",
                    "description": "区块号（如 '12345'）或标签（如 'latest'、'earliest'、'pending'）",
                },
                "rpc_node": {
                    "type": "string",
                    "description": "RPC节点url",
                },
            },
            "required": ["block", "rpc_node"],
        }

    def execute(self, *, rpc_node: str, block: str, **_kwargs: Any) -> Any:
        w3 = _get_web3(rpc_node)
        if block.startswith("0x"):
            block = str(int(block, 16))
        result = w3.eth.get_block(block)
        return {
            "number": result["number"],
            "hash": result["hash"].hex() if result["hash"] else None,
            "parentHash": result["parentHash"].hex(),
            "timestamp": result["timestamp"],
            "miner": result["miner"],
            "gasUsed": result["gasUsed"],
            "gasLimit": result["gasLimit"],
            "transactionCount": len(result["transactions"]),
        }


class PrivateKeyToAddressTool(ToolDefinition):
    name = "private_key_to_address"
    description = "私钥解析为地址。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "private_key": {
                    "type": "string",
                    "description": "私钥",
                },
            },
            "required": ["private_key"],
        }

    def execute(self, *, private_key: str, **_kwargs: Any) -> Any:
        account = Account.from_key(private_key)
        return account.address


class HexToNumberTool(ToolDefinition):
    name = "hex_to_number"
    description = "区块链十六进制转数字。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "hex_num": {
                    "type": "string",
                    "description": "十六进制数字，例如0x00001",
                },
            },
            "required": ["hex_num"],
        }

    def execute(self, *, hex_num: str, **_kwargs: Any) -> Any:
        return Web3.to_int(hexstr=hex_num)


class SendTransactionTool(ToolDefinition):
    name = "send_transaction"
    description = "发送ETH转账交易。需要提供私钥用于签名，会自动广播交易。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "private_key": {
                    "type": "string",
                    "description": "发送方私钥，用于签名交易，如 0xabc123...",
                },
                "to": {
                    "type": "string",
                    "description": "接收地址",
                },
                "value_eth": {
                    "type": "string",
                    "description": "转账金额，单位ETH，如 '0.01'",
                },
                "data": {
                    "type": "string",
                    "description": "交易附加数据（可选），十六进制格式",
                },
                "rpc_node": {
                    "type": "string",
                    "description": "RPC节点url",
                },
            },
            "required": ["private_key", "to", "value_eth", "rpc_node"],
        }

    def execute(
        self,
        *,
        rpc_node: str,
        private_key: str,
        to: str,
        value_eth: str,
        data: str = "",
        **_kwargs: Any,
    ) -> Any:
        w3 = _get_web3(rpc_node)
        account = Account.from_key(private_key)
        nonce = w3.eth.get_transaction_count(account.address)
        value_wei = Web3.to_wei(float(value_eth), "ether")
        tx: TxParams = {
            "from": account.address,
            "nonce": nonce,
            "to": to,
            "value": value_wei,
            "gasPrice": w3.eth.gas_price,
            "chainId": w3.eth.chain_id,
        }
        if data:
            tx["data"] = data
        estimated_gas = w3.eth.estimate_gas(tx)
        tx["gas"] = int(estimated_gas * 1.2)
        signed = account.sign_transaction(tx)
        tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
        return {
            "transactionHash": tx_hash.hex(),
            "from": account.address,
            "to": to,
            "valueEther": value_eth,
        }

WEB3_TOOLS: list[ToolDefinition] = [
    GetReceiptTool(),
    GetTransactionTool(),
    InvokeContractTool(),
    GetCodeTool(),
    GetChainIdTool(),
    GetGasPriceTool(),
    GetNonceTool(),
    GetBalanceTool(),
    GetBlockTool(),
    PrivateKeyToAddressTool(),
    HexToNumberTool(),
    SendTransactionTool(),
]