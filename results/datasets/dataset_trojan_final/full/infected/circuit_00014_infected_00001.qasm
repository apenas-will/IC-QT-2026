OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
qreg q[2];
creg c[2];
u(pi/2,0,pi) q[0];
u(pi,0,pi) q[1];
u(pi/2,0,pi) q[1];
mcphase(pi/4) q[0],q[1];
cx q[0],q[1];
u(pi/2,0,pi) q[0];
u(pi/2,0,pi) q[1];
