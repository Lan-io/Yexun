import { Component } from "react";
import type { ReactNode } from "react";

/** LAN-225: a page that fails to load or to draw says so instead of leaving a blank window. */
export class PageGuard extends Component<{ at: string; home: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidUpdate(prev: { at: string }) {
    if (this.state.failed && prev.at !== this.props.at) this.setState({ failed: false });
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="yx-state" role="alert">
        <h1>页面没有打开</h1>
        <p>可能刚升级过，或网络断开。重新加载一般就好；一直这样请联系管理员。</p>
        <div>
          <button type="button" className="yx-btn" data-main onClick={() => window.location.reload()}>
            重新加载
          </button>
          <a className="yx-btn" href={this.props.home}>
            回到今日
          </a>
        </div>
      </div>
    );
  }
}
